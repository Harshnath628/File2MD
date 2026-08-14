import io
from functools import lru_cache

from PIL import Image

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
}


def is_image_file(extension: str | None) -> bool:
    return (extension or "").lower() in IMAGE_EXTENSIONS


@lru_cache(maxsize=1)
def _get_ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def extract_text_from_image(data: bytes) -> str:
    """Run local OCR on a standalone image and return extracted text."""
    image = Image.open(io.BytesIO(data))
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    engine = _get_ocr_engine()
    result, _ = engine(image)

    if not result:
        return ""

    lines: list[str] = []
    for item in result:
        if len(item) < 2:
            continue
        text = str(item[1]).strip()
        if text:
            lines.append(text)

    return "\n".join(lines)
