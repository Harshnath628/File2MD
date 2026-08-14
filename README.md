# FileToMD

**Upload any file. Get Markdown instantly.**

FileToMD is a local web app that converts documents into clean, copy-ready Markdown. Drop a PDF, Word doc, spreadsheet, or image into the browser, copy the result, and paste it into your notes, editor, or LLM workflow.

Built as a simple tool in the [Tools](https://github.com/) collection by **Harsh Nath Tripathi**.

---

## Features

- Drag-and-drop file upload in the browser
- One-click **Copy** and **Download .md**
- Supports PDF, Word, PowerPoint, Excel, images (local OCR), HTML, CSV, JSON, EPUB, audio, ZIP, and more
- Runs locally on your machine — files never leave your computer
- FastAPI backend with a minimal, focused UI

## Quick start

### 1. Prerequisites

- Python 3.10+
- Windows, macOS, or Linux

### 2. Install

```powershell
cd d:\GITHUB\Tools\markitdown
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e "packages/markitdown[all]"
pip install -r web\requirements.txt
```

### 3. Run

**Option A — Desktop shortcut (Windows)**

Double-click **Start FileToMD** on your desktop.

**Option B — Command line**

```powershell
cd web
python server.py
```

Open **http://127.0.0.1:8080** in your browser.

### 4. Stop the server

Press `Ctrl + C` in the terminal window.

---

## How to use

1. Open the app in your browser
2. Drop a file onto the upload area (or click to browse)
3. Click **Convert to Markdown**
4. Click **Copy** to paste the output anywhere, or **Download .md** to save it

Maximum upload size: **50 MB**.

### Images

Standalone images (PNG, JPG, etc.) are converted with **local OCR** — text is extracted on your machine, no API key required. For best results, use clear screenshots or scans with readable text.

## Project structure

```
markitdown/
├── web/                    # FileToMD web app
│   ├── server.py           # FastAPI entry point
│   ├── routes/             # API routes
│   ├── services/           # Conversion logic
│   ├── static/             # Frontend (HTML, CSS, JS)
│   └── requirements.txt    # Web dependencies
├── packages/markitdown/    # Conversion engine (upstream)
└── .venv/                  # Python virtual environment
```

## API

```http
POST /api/convert
Content-Type: multipart/form-data

file: <your-file>
```

Response:

```json
{
  "markdown": "# Your converted content...",
  "filename": "document.pdf",
  "char_count": 1234
}
```

## Supported formats

| Category   | Formats                                      |
| ---------- | -------------------------------------------- |
| Documents  | PDF, DOCX, DOC, PPTX, PPT, EPUB              |
| Spreadsheets | XLSX, XLS, CSV                             |
| Web & data | HTML, JSON, XML, TXT, MD                     |
| Media      | PNG, JPG, GIF, WEBP, BMP, TIFF (local OCR), WAV, MP3 |
| Archives   | ZIP (iterates contents)                      |

## Development

```powershell
cd web
python server.py
```

The server runs with auto-reload. Edit files in `web/static/` and refresh the browser.

## Credits

FileToMD is built on top of [Microsoft MarkItDown](https://github.com/microsoft/markitdown), an open-source file-to-Markdown conversion library (MIT License).

## License

- FileToMD web app: MIT License
- MarkItDown engine: MIT License (Microsoft)
