import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import APP_NAME, APP_TAGLINE, APP_VERSION, HOST, PORT, STATIC_DIR
from routes.conversion_routes import router as conversion_router

app = FastAPI(
    title=APP_NAME,
    description=APP_TAGLINE,
    version=APP_VERSION,
)
app.include_router(conversion_router)


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    # Reconfigure stdout to UTF-8 so the banner prints on any console
    # (Windows cp1252 consoles otherwise crash on non-ASCII characters).
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print(f"\n  {APP_NAME} v{APP_VERSION}")
    print(f"  {APP_TAGLINE}")
    print(f"  -> http://{HOST}:{PORT}\n")
    uvicorn.run(
        "server:app",
        host=HOST,
        port=PORT,
        reload=True,
        reload_dirs=[str(Path(__file__).parent)],
    )
