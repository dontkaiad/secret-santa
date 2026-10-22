"""Serving the built frontend (single-page app) from the same process."""
from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.errors import ApiError

# Slim container images have no system MIME table, and Python's own knows neither web
# font type; with `nosniff` a font sent as text/plain may be refused. Say it explicitly.
for _ext, _type in ((".woff2", "font/woff2"), (".woff", "font/woff"),
                    (".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml")):
    mimetypes.add_type(_type, _ext)

# default-src 'self' also forbids inline style attributes and scripts, so the
# frontend must not use them (it does not: classes and CSS variables only), and
# no fonts, images, scripts or trackers can come from another domain.
CSP = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def mount_frontend(app: FastAPI, directory: str) -> bool:
    """Serve `directory` with an SPA fallback to index.html. Returns False (and
    mounts nothing) when the directory or its index.html does not exist."""
    root = Path(directory).resolve()
    index = root / "index.html"
    if not directory or not index.is_file():
        return False

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        # Unknown API and health paths stay JSON 404s, never the HTML shell.
        if path == "health" or path == "api" or path.startswith("api/"):
            raise ApiError(404, "not_found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)

    return True
