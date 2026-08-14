import io
from pathlib import Path

from markitdown import MarkItDown
from markitdown._exceptions import (
    FileConversionException,
    MissingDependencyException,
    UnsupportedFormatException,
)
from markitdown._stream_info import StreamInfo

from config import MAX_UPLOAD_BYTES
from services.image_ocr import extract_text_from_image, is_image_file
from services.md_postprocess import postprocess_markdown

_converter = MarkItDown(enable_plugins=False)


class ConversionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _convert_with_markitdown(
    filename: str,
    content_type: str | None,
    data: bytes,
    extension: str,
) -> str:
    stream_info = StreamInfo(
        filename=filename,
        extension=extension or None,
        mimetype=content_type or None,
    )
    stream = io.BytesIO(data)

    try:
        result = _converter.convert_stream(stream, stream_info=stream_info)
    except UnsupportedFormatException as exc:
        raise ConversionError(str(exc)) from exc
    except MissingDependencyException as exc:
        raise ConversionError(str(exc), status_code=422) from exc
    except FileConversionException as exc:
        raise ConversionError(str(exc), status_code=422) from exc
    except Exception as exc:
        raise ConversionError(
            f"Conversion failed: {exc}",
            status_code=500,
        ) from exc

    return result.text_content or ""


def _convert_image(filename: str, content_type: str | None, data: bytes, extension: str) -> str:
    try:
        ocr_text = extract_text_from_image(data)
    except ImportError as exc:
        raise ConversionError(
            "Image OCR is not installed. Run: pip install -r web/requirements.txt",
            status_code=422,
        ) from exc
    except Exception as exc:
        raise ConversionError(
            f"Image OCR failed: {exc}",
            status_code=422,
        ) from exc

    metadata = _convert_with_markitdown(filename, content_type, data, extension).strip()

    parts: list[str] = []
    if ocr_text.strip():
        parts.append(ocr_text.strip())
    if metadata:
        if parts:
            parts.append("")
        parts.append("---")
        parts.append("")
        parts.append(metadata)

    markdown = "\n".join(parts).strip()
    if not markdown:
        raise ConversionError(
            "No readable text found in this image. "
            "Try a clearer screenshot, higher resolution, or an image with visible text.",
            status_code=422,
        )

    return markdown


def convert_upload(filename: str, content_type: str | None, data: bytes) -> str:
    if not filename:
        raise ConversionError("Filename is required.")

    if len(data) == 0:
        raise ConversionError("Uploaded file is empty.")

    if len(data) > MAX_UPLOAD_BYTES:
        raise ConversionError(
            f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
            status_code=413,
        )

    extension = Path(filename).suffix.lower()

    if is_image_file(extension):
        return _convert_image(filename, content_type, data, extension)

    markdown = _convert_with_markitdown(filename, content_type, data, extension)
    if not markdown.strip():
        raise ConversionError(
            "Conversion produced no text. The file may be empty or unsupported.",
            status_code=422,
        )

    markdown = postprocess_markdown(markdown, source_type=extension.lstrip("."))

    return markdown
