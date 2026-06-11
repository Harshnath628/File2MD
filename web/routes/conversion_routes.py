from fastapi import APIRouter, File, UploadFile
from fastapi.responses import JSONResponse

from services.conversion_service import ConversionError, convert_upload

router = APIRouter(prefix="/api", tags=["conversion"])


@router.post("/convert")
async def convert_file(file: UploadFile = File(...)):
    try:
        data = await file.read()
        markdown = convert_upload(
            filename=file.filename or "upload",
            content_type=file.content_type,
            data=data,
        )
        return {
            "markdown": markdown,
            "filename": file.filename,
            "char_count": len(markdown),
        }
    except ConversionError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": str(exc)},
        )
