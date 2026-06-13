from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings, STORAGE_DIR, FRONTEND_DIR
from .db import init_db
from .worker import start_worker
from .cleanup import start_cleanup_worker
from . import comfy_client
from .routers import public_api, web

app = FastAPI(
    title="GKVideo",
    description=(
        "Text/Image-to-Video generation (LTX-2.3, native audio) with a public API. "
        "Human-readable integration guide: /api-docs"
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    init_db()
    start_worker()
    start_cleanup_worker()


@app.get("/health")
def health():
    return {"status": "ok", "comfyui": comfy_client.is_alive()}


app.include_router(public_api.router)
app.include_router(web.router)

# Serve generated files (videos, thumbnails) and uploaded refs.
app.mount("/files", StaticFiles(directory=str(STORAGE_DIR)), name="files")


def _frontend_file(name: str, media_type: str):
    path = FRONTEND_DIR / name
    if not path.is_file():
        return JSONResponse({"detail": f"{name} not found"}, status_code=404)
    return FileResponse(str(path), media_type=media_type)


@app.get("/")
def index():
    return _frontend_file("index.html", "text/html; charset=utf-8")


@app.get("/api-docs")
def api_docs_page():
    return _frontend_file("docs.html", "text/html; charset=utf-8")


@app.get("/docs.css")
def docs_css():
    return _frontend_file("docs.css", "text/css; charset=utf-8")


@app.get("/style.css")
def frontend_css():
    return _frontend_file("style.css", "text/css; charset=utf-8")


@app.get("/app.js")
def frontend_js():
    return _frontend_file("app.js", "application/javascript; charset=utf-8")


# Legacy paths (older bookmarks)
@app.get("/app/style.css")
def legacy_css():
    return _frontend_file("style.css", "text/css; charset=utf-8")


@app.get("/app/app.js")
def legacy_js():
    return _frontend_file("app.js", "application/javascript; charset=utf-8")
