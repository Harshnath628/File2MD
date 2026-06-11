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

_converter = MarkItDown(enable_plugins=False)


class ConversionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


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

    markdown = result.text_content or ""
    if not markdown.strip():
        raise ConversionError(
            "Conversion produced no text. The file may be empty or unsupported.",
            status_code=422,
        )

    return markdown
