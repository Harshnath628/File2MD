from pathlib import Path

APP_NAME = "FileToMD"
APP_TAGLINE = "Upload any file. Get Markdown instantly."
APP_VERSION = "1.0.0"
APP_AUTHOR = "Harsh Nath Tripathi"

STATIC_DIR = Path(__file__).parent / "static"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
HOST = "127.0.0.1"
PORT = 8080
