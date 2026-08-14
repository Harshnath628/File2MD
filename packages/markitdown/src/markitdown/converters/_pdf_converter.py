import sys
import io
import re
from collections import Counter
from typing import BinaryIO, Any

from .._base_converter import DocumentConverter, DocumentConverterResult
from .._stream_info import StreamInfo
from .._exceptions import MissingDependencyException, MISSING_DEPENDENCY_MESSAGE

# Pattern for MasterFormat-style partial numbering (e.g., ".1", ".2", ".10")
PARTIAL_NUMBERING_PATTERN = re.compile(r"^\.\d+$")


def _merge_partial_numbering_lines(text: str) -> str:
    """
    Post-process extracted text to merge MasterFormat-style partial numbering
    with the following text line.

    MasterFormat documents use partial numbering like:
        .1  The intent of this Request for Proposal...
        .2  Available information relative to...

    Some PDF extractors split these into separate lines:
        .1
        The intent of this Request for Proposal...

    This function merges them back together.
    """
    lines = text.split("\n")
    result_lines: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Check if this line is ONLY a partial numbering
        if PARTIAL_NUMBERING_PATTERN.match(stripped):
            # Look for the next non-empty line to merge with
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1

            if j < len(lines):
                # Merge the partial numbering with the next line
                next_line = lines[j].strip()
                result_lines.append(f"{stripped} {next_line}")
                i = j + 1  # Skip past the merged line
            else:
                # No next line to merge with, keep as is
                result_lines.append(line)
                i += 1
        else:
            result_lines.append(line)
            i += 1

    return "\n".join(result_lines)


# Load dependencies
_dependency_exc_info = None
try:
    import pdfminer
    import pdfminer.high_level
    import pdfplumber
except ImportError:
    _dependency_exc_info = sys.exc_info()


ACCEPTED_MIME_TYPE_PREFIXES = [
    "application/pdf",
    "application/x-pdf",
]

ACCEPTED_FILE_EXTENSIONS = [".pdf"]


def _to_markdown_table(table: list[list[str]], include_separator: bool = True) -> str:
    """Convert a 2D list (rows/columns) into a nicely aligned Markdown table.

    Args:
        table: 2D list of cell values
        include_separator: If True, include header separator row (standard markdown).
                          If False, output simple pipe-separated rows.
    """
    if not table:
        return ""

    # Normalize None → ""
    table = [[cell if cell is not None else "" for cell in row] for row in table]

    # Filter out empty rows
    table = [row for row in table if any(cell.strip() for cell in row)]

    if not table:
        return ""

    # Column widths
    col_widths = [max(len(str(cell)) for cell in col) for col in zip(*table)]

    def fmt_row(row: list[str]) -> str:
        return (
            "|"
            + "|".join(str(cell).ljust(width) for cell, width in zip(row, col_widths))
            + "|"
        )

    if include_separator:
        header, *rows = table
        md = [fmt_row(header)]
        md.append("|" + "|".join("-" * w for w in col_widths) + "|")
        for row in rows:
            md.append(fmt_row(row))
    else:
        md = [fmt_row(row) for row in table]

    return "\n".join(md)


def _extract_form_content_from_words(page: Any) -> str | None:
    """
    Extract form-style content from a PDF page by analyzing word positions.
    This handles borderless forms/tables where words are aligned in columns.

    Returns markdown with proper table formatting:
    - Tables have pipe-separated columns with header separator rows
    - Non-table content is rendered as plain text

    Returns None if the page doesn't appear to be a form-style document,
    indicating that pdfminer should be used instead for better text spacing.
    """
    words = page.extract_words(keep_blank_chars=True, x_tolerance=3, y_tolerance=3)
    if not words:
        return None

    # Group words by their Y position (rows)
    y_tolerance = 5
    rows_by_y: dict[float, list[dict]] = {}
    for word in words:
        y_key = round(word["top"] / y_tolerance) * y_tolerance
        if y_key not in rows_by_y:
            rows_by_y[y_key] = []
        rows_by_y[y_key].append(word)

    # Sort rows by Y position
    sorted_y_keys = sorted(rows_by_y.keys())
    page_width = page.width if hasattr(page, "width") else 612

    # First pass: analyze each row
    row_info: list[dict] = []
    for y_key in sorted_y_keys:
        row_words = sorted(rows_by_y[y_key], key=lambda w: w["x0"])
        if not row_words:
            continue

        first_x0 = row_words[0]["x0"]
        last_x1 = row_words[-1]["x1"]
        line_width = last_x1 - first_x0
        combined_text = " ".join(w["text"] for w in row_words)

        # Count distinct x-position groups (columns)
        x_positions = [w["x0"] for w in row_words]
        x_groups: list[float] = []
        for x in sorted(x_positions):
            if not x_groups or x - x_groups[-1] > 50:
                x_groups.append(x)

        # Determine row type
        is_paragraph = line_width > page_width * 0.55 and len(combined_text) > 60

        # Check for MasterFormat-style partial numbering (e.g., ".1", ".2")
        # These should be treated as list items, not table rows
        has_partial_numbering = False
        if row_words:
            first_word = row_words[0]["text"].strip()
            if PARTIAL_NUMBERING_PATTERN.match(first_word):
                has_partial_numbering = True

        row_info.append(
            {
                "y_key": y_key,
                "words": row_words,
                "text": combined_text,
                "x_groups": x_groups,
                "is_paragraph": is_paragraph,
                "num_columns": len(x_groups),
                "has_partial_numbering": has_partial_numbering,
            }
        )

    # Collect ALL x-positions from rows with 3+ columns (table-like rows)
    # This gives us the global column structure
    all_table_x_positions: list[float] = []
    for info in row_info:
        if info["num_columns"] >= 3 and not info["is_paragraph"]:
            all_table_x_positions.extend(info["x_groups"])

    if not all_table_x_positions:
        return None

    # Compute adaptive column clustering tolerance based on gap analysis
    all_table_x_positions.sort()

    # Calculate gaps between consecutive x-positions
    gaps = []
    for i in range(len(all_table_x_positions) - 1):
        gap = all_table_x_positions[i + 1] - all_table_x_positions[i]
        if gap > 5:  # Only significant gaps
            gaps.append(gap)

    # Determine optimal tolerance using statistical analysis
    if gaps and len(gaps) >= 3:
        # Use 70th percentile of gaps as threshold (balances precision/recall)
        sorted_gaps = sorted(gaps)
        percentile_70_idx = int(len(sorted_gaps) * 0.70)
        adaptive_tolerance = sorted_gaps[percentile_70_idx]

        # Clamp tolerance to reasonable range [25, 50]
        adaptive_tolerance = max(25, min(50, adaptive_tolerance))
    else:
        # Fallback to conservative value
        adaptive_tolerance = 35

    # Compute global column boundaries using adaptive tolerance
    global_columns: list[float] = []
    for x in all_table_x_positions:
        if not global_columns or x - global_columns[-1] > adaptive_tolerance:
            global_columns.append(x)

    # Adaptive max column check based on page characteristics
    # Calculate average column width
    if len(global_columns) > 1:
        content_width = global_columns[-1] - global_columns[0]
        avg_col_width = content_width / len(global_columns)

        # Forms with very narrow columns (< 30px) are likely dense text
        if avg_col_width < 30:
            return None

        # Compute adaptive max based on columns per inch
        # Typical forms have 3-8 columns per inch
        columns_per_inch = len(global_columns) / (content_width / 72)

        # If density is too high (> 10 cols/inch), likely not a form
        if columns_per_inch > 10:
            return None

        # Adaptive max: allow more columns for wider pages
        # Standard letter is 612pt wide, so scale accordingly
        adaptive_max_columns = int(20 * (page_width / 612))
        adaptive_max_columns = max(15, adaptive_max_columns)  # At least 15

        if len(global_columns) > adaptive_max_columns:
            return None
    else:
        # Single column, not a form
        return None

    # Now classify each row as table row or not
    # A row is a table row if it has words that align with 2+ of the global columns
    for info in row_info:
        if info["is_paragraph"]:
            info["is_table_row"] = False
            continue

        # Rows with partial numbering (e.g., ".1", ".2") are list items, not table rows
        if info["has_partial_numbering"]:
            info["is_table_row"] = False
            continue

        # Count how many global columns this row's words align with
        aligned_columns: set[int] = set()
        for word in info["words"]:
            word_x = word["x0"]
            for col_idx, col_x in enumerate(global_columns):
                if abs(word_x - col_x) < 40:
                    aligned_columns.add(col_idx)
                    break

        # If row uses 2+ of the established columns, it's a table row
        info["is_table_row"] = len(aligned_columns) >= 2

    # Find table regions (consecutive table rows)
    table_regions: list[tuple[int, int]] = []  # (start_idx, end_idx)
    i = 0
    while i < len(row_info):
        if row_info[i]["is_table_row"]:
            start_idx = i
            while i < len(row_info) and row_info[i]["is_table_row"]:
                i += 1
            end_idx = i
            table_regions.append((start_idx, end_idx))
        else:
            i += 1

    # Check if enough rows are table rows (at least 20%)
    total_table_rows = sum(end - start for start, end in table_regions)
    if len(row_info) > 0 and total_table_rows / len(row_info) < 0.2:
        return None

    # Build output - collect table data first, then format with proper column widths
    result_lines: list[str] = []
    num_cols = len(global_columns)

    # Helper function to extract cells from a row
    def extract_cells(info: dict) -> list[str]:
        cells: list[str] = ["" for _ in range(num_cols)]
        for word in info["words"]:
            word_x = word["x0"]
            # Find the correct column using boundary ranges
            assigned_col = num_cols - 1  # Default to last column
            for col_idx in range(num_cols - 1):
                col_end = global_columns[col_idx + 1]
                if word_x < col_end - 20:
                    assigned_col = col_idx
                    break
            if cells[assigned_col]:
                cells[assigned_col] += " " + word["text"]
            else:
                cells[assigned_col] = word["text"]
        return cells

    # Process rows, collecting table data for proper formatting
    idx = 0
    while idx < len(row_info):
        info = row_info[idx]

        # Check if this row starts a table region
        table_region = None
        for start, end in table_regions:
            if idx == start:
                table_region = (start, end)
                break

        if table_region:
            start, end = table_region
            # Collect all rows in this table
            table_data: list[list[str]] = []
            for table_idx in range(start, end):
                cells = extract_cells(row_info[table_idx])
                table_data.append(cells)

            # Calculate column widths for this table
            if table_data:
                col_widths = [
                    max(len(row[col]) for row in table_data) for col in range(num_cols)
                ]
                # Ensure minimum width of 3 for separator dashes
                col_widths = [max(w, 3) for w in col_widths]

                # Format header row
                header = table_data[0]
                header_str = (
                    "| "
                    + " | ".join(
                        cell.ljust(col_widths[i]) for i, cell in enumerate(header)
                    )
                    + " |"
                )
                result_lines.append(header_str)

                # Format separator row
                separator = (
                    "| "
                    + " | ".join("-" * col_widths[i] for i in range(num_cols))
                    + " |"
                )
                result_lines.append(separator)

                # Format data rows
                for row in table_data[1:]:
                    row_str = (
                        "| "
                        + " | ".join(
                            cell.ljust(col_widths[i]) for i, cell in enumerate(row)
                        )
                        + " |"
                    )
                    result_lines.append(row_str)

            idx = end  # Skip to end of table region
        else:
            # Check if we're inside a table region (not at start)
            in_table = False
            for start, end in table_regions:
                if start < idx < end:
                    in_table = True
                    break

            if not in_table:
                # Non-table content
                result_lines.append(info["text"])
            idx += 1

    return "\n".join(result_lines)


def _extract_tables_from_words(page: Any) -> list[list[list[str]]]:
    """
    Extract tables from a PDF page by analyzing word positions.
    This handles borderless tables where words are aligned in columns.

    This function is designed for structured tabular data (like invoices),
    not for multi-column text layouts in scientific documents.
    """
    words = page.extract_words(keep_blank_chars=True, x_tolerance=3, y_tolerance=3)
    if not words:
        return []

    # Group words by their Y position (rows)
    y_tolerance = 5
    rows_by_y: dict[float, list[dict]] = {}
    for word in words:
        y_key = round(word["top"] / y_tolerance) * y_tolerance
        if y_key not in rows_by_y:
            rows_by_y[y_key] = []
        rows_by_y[y_key].append(word)

    # Sort rows by Y position
    sorted_y_keys = sorted(rows_by_y.keys())

    # Find potential column boundaries by analyzing x positions across all rows
    all_x_positions = []
    for words_in_row in rows_by_y.values():
        for word in words_in_row:
            all_x_positions.append(word["x0"])

    if not all_x_positions:
        return []

    # Cluster x positions to find column starts
    all_x_positions.sort()
    x_tolerance_col = 20
    column_starts: list[float] = []
    for x in all_x_positions:
        if not column_starts or x - column_starts[-1] > x_tolerance_col:
            column_starts.append(x)

    # Need at least 3 columns but not too many (likely text layout, not table)
    if len(column_starts) < 3 or len(column_starts) > 10:
        return []

    # Find rows that span multiple columns (potential table rows)
    table_rows = []
    for y_key in sorted_y_keys:
        words_in_row = sorted(rows_by_y[y_key], key=lambda w: w["x0"])

        # Assign words to columns
        row_data = [""] * len(column_starts)
        for word in words_in_row:
            # Find the closest column
            best_col = 0
            min_dist = float("inf")
            for i, col_x in enumerate(column_starts):
                dist = abs(word["x0"] - col_x)
                if dist < min_dist:
                    min_dist = dist
                    best_col = i

            if row_data[best_col]:
                row_data[best_col] += " " + word["text"]
            else:
                row_data[best_col] = word["text"]

        # Only include rows that have content in multiple columns
        non_empty = sum(1 for cell in row_data if cell.strip())
        if non_empty >= 2:
            table_rows.append(row_data)

    # Validate table quality - tables should have:
    # 1. Enough rows (at least 3 including header)
    # 2. Short cell content (tables have concise data, not paragraphs)
    # 3. Consistent structure across rows
    if len(table_rows) < 3:
        return []

    # Check if cells contain short, structured data (not long text)
    long_cell_count = 0
    total_cell_count = 0
    for row in table_rows:
        for cell in row:
            if cell.strip():
                total_cell_count += 1
                # If cell has more than 30 chars, it's likely prose text
                if len(cell.strip()) > 30:
                    long_cell_count += 1

    # If more than 30% of cells are long, this is probably not a table
    if total_cell_count > 0 and long_cell_count / total_cell_count > 0.3:
        return []

    return [table_rows]


def _collect_font_metrics(pdf: Any) -> dict[float, int]:
    """Collect font size frequencies across all pages.

    Returns a dict mapping font_size -> total_character_count. Each page is
    closed after reading so this metrics pass keeps memory constant even
    though it precedes the main extraction pass.
    """
    size_counts: Counter = Counter()
    for page in pdf.pages:
        try:
            words = page.extract_words(
                extra_attrs=["size", "fontname"],
                keep_blank_chars=True,
                x_tolerance=3,
                y_tolerance=3,
            )
            for word in words:
                font_size = round(float(word.get("size", 0)), 1)
                if font_size > 0:
                    size_counts[font_size] += len(word.get("text", ""))
        except Exception:
            continue
        finally:
            try:
                page.close()
            except Exception:
                pass
    return dict(size_counts)


def _build_heading_map(size_counts: dict[float, int]) -> dict[float, int]:
    """Build a mapping from font_size -> heading_level (1-3).

    The modal font size (most characters) is body text.
    Only sizes significantly larger than modal AND used sparingly (< 15% of
    total characters) qualify as headings — this prevents presentation slides
    where most text is large from marking everything as a heading.

    Returns: {font_size: heading_level} for sizes that qualify as headings.
    """
    if not size_counts:
        return {}

    # Modal = the size with the most total characters
    modal_size = max(size_counts, key=size_counts.get)  # type: ignore[arg-type]
    if modal_size <= 0:
        return {}

    total_chars = sum(size_counts.values())

    # Presentation/slide detection: if 4+ font sizes each account for >5%
    # of characters, the document has too varied a typographic palette for
    # reliable font-based heading detection. Skip it entirely.
    significant_sizes = sum(
        1 for count in size_counts.values()
        if count / total_chars > 0.05
    )
    if significant_sizes >= 4:
        return {}

    # Collect candidate heading sizes: larger than modal, used sparingly
    candidates: list[tuple[float, float]] = []
    for size in sorted(size_counts.keys(), reverse=True):
        if size <= modal_size:
            continue
        ratio = size / modal_size
        char_fraction = size_counts[size] / total_chars
        # Headings should be rare — if a "heading" size accounts for
        # >10% of all characters, it's likely body text
        if char_fraction > 0.10:
            continue
        if ratio >= 1.3:
            candidates.append((size, ratio))

    if not candidates:
        return {}

    # Sort by size descending, assign levels to at most 3 distinct sizes
    candidates.sort(key=lambda x: -x[0])
    heading_map: dict[float, int] = {}
    level = 1
    for size, ratio in candidates:
        if level > 3:
            break
        heading_map[size] = level
        level += 1

    return heading_map


def _is_presentation(size_counts: dict[float, int]) -> bool:
    """Detect slide/presentation-style PDFs by typographic spread.

    Presentations use many large font sizes, each covering a meaningful share
    of the text. Such PDFs place text as positioned boxes rather than reflowed
    paragraphs, so pdfminer's paragraph-oriented extraction interleaves their
    columns — this is where column-aware extraction helps. Prose documents
    (papers, reports) are left to pdfminer, which handles their spacing and
    column ordering well.
    """
    if not size_counts:
        return False
    total = sum(size_counts.values())
    if total == 0:
        return False
    significant = sum(1 for c in size_counts.values() if c / total > 0.05)
    return significant >= 4


def _find_column_gutter(words: list[dict], page_width: float) -> float | None:
    """Detect the widest central empty vertical band (column gutter).

    Builds a vertical whitespace projection over the page's x-range and finds
    the widest empty band whose center lies in the middle 30-70% of the page.
    Returns the gutter's center x-coordinate, or None for single-column pages.

    This implements the core of the XY-cut algorithm for two-column reading order.
    """
    W = int(page_width)
    if W <= 0:
        return None

    cov = [0] * (W + 2)
    for w in words:
        x0 = max(0, int(w["x0"]))
        x1 = min(W, int(w["x1"]))
        for x in range(x0, x1 + 1):
            cov[x] += 1

    bands: list[tuple[int, int]] = []
    start: int | None = None
    for x in range(W + 1):
        if cov[x] == 0:
            if start is None:
                start = x
        else:
            if start is not None and x - start >= 12:
                bands.append((start, x))
            start = None

    # Only consider gutters centered in the middle of the page
    central = [
        (a, b) for a, b in bands
        if 0.30 * W <= (a + b) / 2 <= 0.70 * W
    ]
    if not central:
        return None

    a, b = max(central, key=lambda p: p[1] - p[0])
    return (a + b) / 2


def _lines_from_words(
    words: list[dict], heading_map: dict[float, int], y_tolerance: int = 5
) -> list[str]:
    """Group words into lines by Y position, applying heading markers."""
    rows_by_y: dict[float, list[dict]] = {}
    for word in words:
        y_key = round(word["top"] / y_tolerance) * y_tolerance
        rows_by_y.setdefault(y_key, []).append(word)

    lines: list[str] = []
    for y_key in sorted(rows_by_y.keys()):
        row_words = sorted(rows_by_y[y_key], key=lambda w: w["x0"])
        line_text = " ".join(w["text"] for w in row_words).strip()
        if not line_text:
            continue

        # Dominant font size for this line (by character count)
        line_size_counts: Counter = Counter()
        for w in row_words:
            sz = round(float(w.get("size", 0)), 1)
            line_size_counts[sz] += len(w.get("text", ""))
        dominant_size = (
            max(line_size_counts, key=line_size_counts.get)  # type: ignore[arg-type]
            if line_size_counts else 0
        )

        heading_level = heading_map.get(dominant_size)
        word_count = len(line_text.split())
        if heading_level and word_count <= 12 and len(line_text) < 120:
            lines.append(f"{'#' * heading_level} {line_text}")
        else:
            lines.append(line_text)

    return lines


def _extract_text_with_headings(page: Any, heading_map: dict[float, int]) -> str:
    """Extract text from a page with heading markers and multi-column reading order.

    Detects two-column layouts via whitespace-gutter analysis and reads each
    column top-to-bottom (instead of interleaving lines across columns).
    Full-width elements (titles spanning the gutter) act as band separators.
    """
    # keep_blank_chars=False lets pdfplumber infer word boundaries from
    # positional gaps — essential for PDFs that lack literal space glyphs
    # (common in academic papers), matching pdfminer's LAParams spacing.
    words = page.extract_words(
        extra_attrs=["size", "fontname"],
        keep_blank_chars=False,
        x_tolerance=2,
        y_tolerance=3,
    )
    if not words:
        text = page.extract_text()
        return text.strip() if text else ""

    gutter = _find_column_gutter(words, page.width)

    # Single-column page: straightforward top-to-bottom read
    if gutter is None:
        return "\n".join(_lines_from_words(words, heading_map))

    # Two-column page: split into full-width / left / right
    tol = 3
    full: list[dict] = []
    left: list[dict] = []
    right: list[dict] = []
    for w in words:
        if w["x0"] < gutter - tol and w["x1"] > gutter + tol:
            full.append(w)
        elif w["x1"] <= gutter + tol:
            left.append(w)
        else:
            right.append(w)

    # Guard against false-positive gutters: both columns must hold a
    # meaningful share of the words, otherwise treat as single column.
    total = len(words)
    if (
        total == 0
        or len(left) < total * 0.15
        or len(right) < total * 0.15
    ):
        return "\n".join(_lines_from_words(words, heading_map))

    # Full-width lines segment the page into vertical bands
    full_rows: dict[float, list[dict]] = {}
    for w in full:
        y_key = round(w["top"] / 5) * 5
        full_rows.setdefault(y_key, []).append(w)
    full_ys = sorted(full_rows.keys())

    boundaries = [float("-inf")] + full_ys + [float("inf")]
    out: list[str] = []
    for i in range(len(boundaries) - 1):
        lo, hi = boundaries[i], boundaries[i + 1]
        # Emit the full-width line that opens this band
        if i > 0:
            fy = full_ys[i - 1]
            fw = sorted(full_rows[fy], key=lambda w: w["x0"])
            for line in _lines_from_words(fw, heading_map):
                out.append(line)
        seg_left = [w for w in left if lo <= w["top"] < hi]
        seg_right = [w for w in right if lo <= w["top"] < hi]
        out.extend(_lines_from_words(seg_left, heading_map))
        out.extend(_lines_from_words(seg_right, heading_map))

    return "\n".join(out)


class PdfConverter(DocumentConverter):
    """
    Converts PDFs to Markdown.
    Supports extracting tables into aligned Markdown format (via pdfplumber).
    Uses font-size analysis to detect headings (H1/H2/H3).
    Falls back to pdfminer if pdfplumber is missing or fails.
    """

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()

        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True

        for prefix in ACCEPTED_MIME_TYPE_PREFIXES:
            if mimetype.startswith(prefix):
                return True

        return False

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        if _dependency_exc_info is not None:
            raise MissingDependencyException(
                MISSING_DEPENDENCY_MESSAGE.format(
                    converter=type(self).__name__,
                    extension=".pdf",
                    feature="pdf",
                )
            ) from _dependency_exc_info[1].with_traceback(
                _dependency_exc_info[2]
            )  # type: ignore[union-attr]

        assert isinstance(file_stream, io.IOBase)

        # Read file stream into BytesIO for compatibility with pdfplumber
        pdf_bytes = io.BytesIO(file_stream.read())

        try:
            # Single pdfplumber.open, two internal passes over the pages:
            #   Pass 1: collect font size metrics (document-type + headings)
            #   Pass 2: extract content with the chosen strategy
            heading_map: dict[float, int] = {}
            presentation = False

            markdown_chunks: list[str] = []
            form_page_count = 0
            plain_page_indices: list[int] = []

            with pdfplumber.open(pdf_bytes) as pdf:
                # Pass 1: font metrics for heading + document-type detection.
                # (_collect_font_metrics closes each page after reading.)
                try:
                    size_counts = _collect_font_metrics(pdf)
                    heading_map = _build_heading_map(size_counts)
                    presentation = _is_presentation(size_counts)
                except Exception:
                    heading_map = {}
                    presentation = False

                # Pass 2: extract content page by page
                for page_idx, page in enumerate(pdf.pages):
                    page_content = _extract_form_content_from_words(page)

                    if page_content is not None:
                        form_page_count += 1
                        if page_content.strip():
                            markdown_chunks.append(page_content)
                    else:
                        plain_page_indices.append(page_idx)
                        # Column-aware extraction only for slide/presentation
                        # layouts, where pdfminer interleaves positioned columns.
                        # Prose documents keep pdfminer's superior spacing.
                        if presentation:
                            text = _extract_text_with_headings(page, heading_map)
                            if text and text.strip():
                                markdown_chunks.append(text.strip())
                        else:
                            text = page.extract_text()
                            if text and text.strip():
                                markdown_chunks.append(text.strip())

                    page.close()  # Free cached page data immediately

            # For prose documents with no form pages, prefer pdfminer's
            # whole-document extraction (best paragraph spacing / reading order).
            if not presentation and form_page_count == 0:
                pdf_bytes.seek(0)
                markdown = pdfminer.high_level.extract_text(pdf_bytes)
            else:
                markdown = "\n\n".join(markdown_chunks).strip()

            # If we extracted nothing at all, fall back to pdfminer whole-doc.
            if not markdown:
                pdf_bytes.seek(0)
                markdown = pdfminer.high_level.extract_text(pdf_bytes)

        except Exception:
            # Fallback if pdfplumber fails
            pdf_bytes.seek(0)
            markdown = pdfminer.high_level.extract_text(pdf_bytes)

        # Fallback if still empty
        if not markdown:
            pdf_bytes.seek(0)
            markdown = pdfminer.high_level.extract_text(pdf_bytes)

        # Post-process to merge MasterFormat-style partial numbering with following text
        markdown = _merge_partial_numbering_lines(markdown)

        return DocumentConverterResult(markdown=markdown)
