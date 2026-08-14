"""
Post-processing pipeline for raw markdown output from markitdown.

Applies heuristic cleanups that the upstream converter doesn't handle:
bullet normalization, slide-number stripping, false-table repair,
heading inference, and paragraph merging.
"""

import re
from typing import Optional

# ---------------------------------------------------------------------------
# 1. Unicode bullet normalization
# ---------------------------------------------------------------------------
# Matches lines starting with common Unicode bullets followed by content
_UNICODE_BULLET_RE = re.compile(
    r"^(\s*)[■●►▸▪▶•–—]\s*(.+)$", re.MULTILINE
)

# Standalone bullet on its own line (content is on the next line)
_STANDALONE_BULLET_RE = re.compile(r"^\s*[■●►▸▪▶•]\s*$")


def _normalize_bullets(text: str) -> str:
    """Convert inline Unicode bullets to markdown lists; drop stray bullet glyphs.

    - "■ Some text" on one line → "- Some text"
    - A standalone "■" line (the glyph got separated from its text during PDF
      extraction) is removed here; semantic list reconstruction re-derives the
      list structure afterward, independent of where the glyph landed.
    """
    lines = text.split("\n")
    kept: list[str] = []
    for line in lines:
        if _STANDALONE_BULLET_RE.match(line):
            continue  # drop orphaned bullet glyph
        kept.append(line)
    text = "\n".join(kept)
    return _UNICODE_BULLET_RE.sub(r"\1- \2", text)


# ---------------------------------------------------------------------------
# 2. Orphan slide / page number stripping
# ---------------------------------------------------------------------------
# A line that is ONLY a number like "1.2", "1.23", "12", or a bare float,
# sitting alone (possibly with whitespace). Excludes numbered list items
# (e.g. "1. Something") by requiring end-of-line after the number.
_SLIDE_NUMBER_RE = re.compile(
    r"^\s*\d{1,3}(?:\.\d{1,3})?\s*$"
)

# Copyright / boilerplate lines that repeat on every slide.
# Match anywhere in the line (a leading slide number may be glued on)
# and tolerate the replacement char for an undecodable © glyph.
_BOILERPLATE_RE = re.compile(
    r"(Copyright\s*[©�]|McGraw-Hill\s+Companies|Permission required for reproduction)",
    re.IGNORECASE,
)


def _strip_slide_numbers(text: str) -> str:
    """Remove orphan slide/page numbers and repeating copyright lines."""
    lines = text.split("\n")
    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if _SLIDE_NUMBER_RE.match(stripped):
            continue
        if _BOILERPLATE_RE.search(stripped):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


# ---------------------------------------------------------------------------
# 3. False table detection and repair
# ---------------------------------------------------------------------------
_TABLE_ROW_RE = re.compile(r"^\|(.+)\|$")
_SEPARATOR_ROW_RE = re.compile(r"^\|[\s\-:|]+\|$")


def _is_false_table(table_lines: list[str]) -> bool:
    """Detect tables that are actually broken paragraphs.

    Heuristics:
    - Most cells contain 1-3 word fragments (sentence was chopped into columns)
    - Reassembled text reads as coherent prose
    - Too many columns for the content length
    """
    data_rows = [
        l for l in table_lines
        if _TABLE_ROW_RE.match(l.strip()) and not _SEPARATOR_ROW_RE.match(l.strip())
    ]
    if len(data_rows) < 1:
        return False

    total_cells = 0
    fragment_cells = 0
    all_cell_text: list[str] = []

    for row in data_rows:
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        for cell in cells:
            if not cell:
                continue
            total_cells += 1
            all_cell_text.append(cell)
            words = cell.split()
            if len(words) <= 2:
                fragment_cells += 1

    if total_cells == 0:
        return False

    fragment_ratio = fragment_cells / total_cells

    # If >60% of cells are tiny fragments, this is probably a broken paragraph
    if fragment_ratio > 0.6 and total_cells > 4:
        return True

    # Check column count: if a table has 7+ columns and most cells are short
    first_data = data_rows[0]
    col_count = len(first_data.strip().strip("|").split("|"))
    if col_count >= 7 and fragment_ratio > 0.5:
        return True

    return False


def _reassemble_table_as_text(table_lines: list[str]) -> str:
    """Reassemble a false table back into flowing text."""
    words: list[str] = []
    for line in table_lines:
        if _SEPARATOR_ROW_RE.match(line.strip()):
            continue
        match = _TABLE_ROW_RE.match(line.strip())
        if match:
            cells = [c.strip() for c in match.group(1).split("|")]
            for cell in cells:
                if cell:
                    words.append(cell)
    return " ".join(words)


def _repair_false_tables(text: str) -> str:
    """Find markdown tables that are actually broken paragraphs and fix them."""
    lines = text.split("\n")
    result: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        # Detect start of a markdown table
        if _TABLE_ROW_RE.match(line.strip()):
            table_lines: list[str] = []
            j = i
            while j < len(lines) and (
                _TABLE_ROW_RE.match(lines[j].strip())
                or _SEPARATOR_ROW_RE.match(lines[j].strip())
            ):
                table_lines.append(lines[j])
                j += 1

            if _is_false_table(table_lines):
                reassembled = _reassemble_table_as_text(table_lines)
                result.append(reassembled)
            else:
                result.extend(table_lines)
            i = j
        else:
            result.append(line)
            i += 1

    return "\n".join(result)


# ---------------------------------------------------------------------------
# 4. Text-pattern heading detection
# ---------------------------------------------------------------------------
# Patterns like "1-1 DATA COMMUNICATIONS" or "1-3   THE INTERNET"
_SECTION_HEADING_RE = re.compile(
    r"^(\d+-\d+)\s+([A-Z][A-Z\s]+[A-Z])$"
)

# "Chapter N" or "Chapter N Title"
_CHAPTER_HEADING_RE = re.compile(
    r"^(Chapter\s+\d+)\s*(.*)$", re.IGNORECASE
)

# Sub-section patterns: standalone title-case short lines that look
# like section headers (1-6 words, starts with capital, no period at end).
# Must be preceded and followed by a blank line to avoid false matches.
_SUBSECTION_HEADING_RE = re.compile(
    r"^([A-Z][a-zA-Z]+(?:\s+[A-Za-z()]+){0,5})\s*$"
)

# "Figure N.N" captions (caption text on the same line)
_FIGURE_RE = re.compile(
    r"^(Figure\s+\d+\.\d+)\s+(.*)", re.IGNORECASE
)

# "Figure N.N" alone on a line (caption is on the following line)
_FIGURE_LABEL_ONLY_RE = re.compile(
    r"^(Figure\s+\d+\.\d+)\s*$", re.IGNORECASE
)


def _merge_split_figure_captions(text: str) -> str:
    """Merge a bare 'Figure N.N' line with its caption on the next line."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = _FIGURE_LABEL_ONLY_RE.match(lines[i].strip())
        if m:
            # find the next non-blank line as the caption
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and not lines[j].strip().startswith("#"):
                out.append(f"{m.group(1)} {lines[j].strip()}")
                i = j + 1
                continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)

# "Topics discussed in this section:" — meta-text to de-emphasize
_TOPICS_LINE_RE = re.compile(
    r"^Topics discussed in this section:\s*$", re.IGNORECASE
)


def _infer_headings(text: str) -> str:
    """Detect heading patterns and wrap them in markdown heading syntax."""
    lines = text.split("\n")
    result: list[str] = []

    for i, line in enumerate(lines):
        stripped = line.strip()

        # Skip lines already formatted as headings
        if stripped.startswith("#"):
            result.append(line)
            continue

        # Chapter headings → H1
        m = _CHAPTER_HEADING_RE.match(stripped)
        if m:
            title = m.group(1)
            subtitle = m.group(2).strip()
            if subtitle:
                result.append(f"# {title}: {subtitle}")
            else:
                result.append(f"# {title}")
            continue

        # Major section headings like "1-1 DATA COMMUNICATIONS" → H2
        m = _SECTION_HEADING_RE.match(stripped)
        if m:
            section_num = m.group(1)
            section_title = m.group(2).strip().title()
            result.append(f"## {section_num} {section_title}")
            continue

        # Figure captions → blockquote
        m = _FIGURE_RE.match(stripped)
        if m:
            result.append(f"> *{m.group(1)}: {m.group(2).strip()}*")
            continue

        # "Topics discussed" meta-lines → smaller text
        if _TOPICS_LINE_RE.match(stripped):
            result.append(f"*{stripped}*")
            continue

        # Sub-section headings: short title-case lines with a blank line before,
        # not ending in punctuation, and not followed by a lowercase sentence
        # continuation (which would mean the line is wrapped prose, not a title).
        if (
            _SUBSECTION_HEADING_RE.match(stripped)
            and len(stripped.split()) <= 5
            and not stripped.endswith(",")
            and not stripped.endswith(".")
            and not stripped.endswith(")")
            and not re.search(r"\b[A-Z]{2,}\)$", stripped)
        ):
            prev_blank = (i == 0) or (not lines[i - 1].strip())
            # Find the next non-blank line
            next_stripped = ""
            for j in range(i + 1, min(i + 3, len(lines))):
                if lines[j].strip():
                    next_stripped = lines[j].strip()
                    break
            next_is_continuation = bool(next_stripped) and next_stripped[0].islower()
            if prev_blank and not next_is_continuation:
                result.append(f"### {stripped}")
                continue

        result.append(line)

    return "\n".join(result)


# ---------------------------------------------------------------------------
# 4b. Semantic list reconstruction
# ---------------------------------------------------------------------------
# "ABBR – Expansion" or "Name - detail" style entries (en-dash or hyphen)
_ABBR_ENTRY_RE = re.compile(r"^[A-Z][A-Za-z0-9 /()&.]{0,40}\s[–—-]\s\S")


def _looks_like_list_item(line: str) -> bool:
    """Heuristic: does this line look like a standalone list item?

    Uses pattern signals (not just length) so wrapped prose isn't mistaken
    for a list:
      - ends with a comma (enumerated entry)
      - "ABBR – Expansion" / "Name - detail" form
      - a short 1-3 word Title/proper-noun phrase (e.g. "Full Duplex", "Audio")
    """
    s = line.strip()
    if not s:
        return False
    if s.startswith(("-", "#", ">", "|", "*")):
        return False
    if len(s) > 80:
        return False
    # Enumerated entry ending in a comma
    if s.endswith(","):
        return True
    # "ABBR – Expansion" style
    if _ABBR_ENTRY_RE.match(s):
        return True
    # Short capitalized phrase with no terminal punctuation
    words = s.split()
    if (
        len(words) <= 3
        and s[0].isupper()
        and not s.endswith((".", ":", "?", "!"))
    ):
        return True
    return False


def _reconstruct_lists(text: str) -> str:
    """Bulletize runs of sibling item-like lines.

    Independent of Unicode bullet glyphs (which PDF extraction often scrambles).
    A run of 2+ consecutive item-like lines directly under a heading, or a run
    of 3+ item-like lines anywhere, is converted to a markdown bullet list.
    """
    lines = text.split("\n")
    result: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Skip blanks and already-structured lines
        if not stripped or stripped.startswith(("-", "#", ">", "|")):
            result.append(line)
            i += 1
            continue

        # Gather a maximal run of consecutive item-like lines (blanks allowed
        # between items but not required)
        run: list[int] = []
        j = i
        while j < n:
            cand = lines[j].strip()
            if not cand:
                # allow a single blank line inside a run, then stop if next
                # isn't an item
                if run and j + 1 < n and _looks_like_list_item(lines[j + 1]):
                    j += 1
                    continue
                break
            if _looks_like_list_item(lines[j]):
                run.append(j)
                j += 1
            else:
                break

        # Determine context: is this run right after a heading?
        prev_nonblank = ""
        for k in range(len(result) - 1, -1, -1):
            if result[k].strip():
                prev_nonblank = result[k].strip()
                break
        after_heading = prev_nonblank.startswith("#")

        threshold = 2 if after_heading else 3
        if len(run) >= threshold:
            for idx in run:
                result.append(f"- {lines[idx].strip()}")
            i = j
        else:
            result.append(line)
            i += 1

    return "\n".join(result)


# ---------------------------------------------------------------------------
# 5. Paragraph merging
# ---------------------------------------------------------------------------
_ENDS_MID_SENTENCE = re.compile(r"[a-z,;]\s*$")
_STARTS_LOWERCASE = re.compile(r"^[a-z]")
_IS_LIST_ITEM = re.compile(r"^\s*[-*•■●►]\s|^\s*\d+[.)]\s")
_IS_HEADING = re.compile(r"^#{1,6}\s")
_IS_BLOCKQUOTE = re.compile(r"^>\s")
_IS_TABLE_ROW2 = re.compile(r"^\|")


def _merge_broken_paragraphs(text: str) -> str:
    """Merge lines that were split by PDF column width back into paragraphs.

    Join when:
    - Current line ends mid-sentence (lowercase, comma, semicolon)
    - Next line starts lowercase
    - Neither line is a list item, heading, blockquote, or table
    """
    lines = text.split("\n")
    if not lines:
        return text

    merged: list[str] = []
    i = 0

    while i < len(lines):
        current = lines[i]

        # Don't merge special markdown elements
        if (
            _IS_LIST_ITEM.match(current)
            or _IS_HEADING.match(current)
            or _IS_BLOCKQUOTE.match(current)
            or _IS_TABLE_ROW2.match(current)
            or not current.strip()
        ):
            merged.append(current)
            i += 1
            continue

        # Try to merge with subsequent lines
        while i + 1 < len(lines):
            next_line = lines[i + 1]
            next_stripped = next_line.strip()

            if not next_stripped:
                break
            if _IS_LIST_ITEM.match(next_line):
                break
            if _IS_HEADING.match(next_line):
                break
            if _IS_BLOCKQUOTE.match(next_line):
                break
            if _IS_TABLE_ROW2.match(next_line):
                break

            current_stripped = current.rstrip()
            # Merge if current ends mid-sentence and next continues it
            if (
                _ENDS_MID_SENTENCE.search(current_stripped)
                and _STARTS_LOWERCASE.match(next_stripped)
            ):
                current = current_stripped + " " + next_stripped
                i += 1
            else:
                break

        merged.append(current)
        i += 1

    return "\n".join(merged)


# ---------------------------------------------------------------------------
# 6. Header/footer stripping (cross-page repeated lines)
# ---------------------------------------------------------------------------
def _strip_repeated_headers(text: str) -> str:
    """Remove lines that appear 3+ times (likely page headers/footers)."""
    lines = text.split("\n")
    line_counts: dict[str, int] = {}

    for line in lines:
        key = line.strip()
        if key and len(key) < 120:
            line_counts[key] = line_counts.get(key, 0) + 1

    # Lines appearing 3+ times are likely headers/footers
    repeated = {k for k, v in line_counts.items() if v >= 3}
    if not repeated:
        return text

    return "\n".join(
        line for line in lines if line.strip() not in repeated
    )


# ---------------------------------------------------------------------------
# 7. Collapse excessive blank lines
# ---------------------------------------------------------------------------
def _collapse_blanks(text: str) -> str:
    """Collapse 3+ consecutive blank lines into 2."""
    return re.sub(r"\n{3,}", "\n\n", text)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def postprocess_markdown(text: str, *, source_type: Optional[str] = None) -> str:
    """Run the full post-processing pipeline on raw markdown.

    Args:
        text: Raw markdown from markitdown converter.
        source_type: Optional hint about the source format (e.g., "pdf", "docx").
                     Some steps only apply to specific formats.

    Returns:
        Cleaned and structured markdown.
    """
    if not text or not text.strip():
        return text

    # Order matters: repair tables before heading detection,
    # strip noise before merging paragraphs

    # Phase 1: Remove noise
    text = _strip_slide_numbers(text)
    text = _strip_repeated_headers(text)

    # Phase 2: Fix structural errors
    text = _repair_false_tables(text)
    text = _normalize_bullets(text)
    text = _merge_split_figure_captions(text)

    # Phase 3: Add structure
    text = _infer_headings(text)

    # Phase 4: Clean up flow — merge wrapped prose first, THEN reconstruct
    # lists so paragraph fragments aren't mistaken for list items.
    text = _merge_broken_paragraphs(text)
    text = _reconstruct_lists(text)
    text = _collapse_blanks(text)

    return text.strip()
