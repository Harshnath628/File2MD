# FileToMD Web App

The browser interface and API for [FileToMD](../README.md).

## Run locally

```powershell
cd d:\GITHUB\Tools\markitdown\web
..\.venv\Scripts\python.exe server.py
```

Open **http://127.0.0.1:8080**.

## Stack

- **Backend:** FastAPI + MarkItDown + local image OCR (RapidOCR)
- **Frontend:** HTML, CSS, vanilla JavaScript

## Image OCR

PNG, JPG, WEBP, and other standalone images are processed with local OCR before Markdown is returned. Install image dependencies with:

```powershell
pip install -r web\requirements.txt
```

## Endpoints

| Method | Path           | Description              |
| ------ | -------------- | ------------------------ |
| GET    | `/`            | Web UI                   |
| POST   | `/api/convert` | Upload file, get Markdown |
