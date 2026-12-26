"""Servimento opcional da SPA compilada (React/Vite) diretamente pela API FastAPI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from src.core.logging import logger

RESERVED_PREFIXES = frozenset({"api", "mcp", "s"})
RESERVED_EXACT_PATHS = frozenset({"health", "docs", "redoc", "openapi.json"})
ASSETS_CACHE_CONTROL = "public, max-age=31536000, immutable"
INDEX_CACHE_CONTROL = "no-cache"
STATIC_FILE_CACHE_CONTROL = "public, max-age=3600"


class CachedStaticFiles(StaticFiles):
    """StaticFiles com cabeçalho Cache-Control configurável para assets com hash."""

    def __init__(self, *args: Any, cache_control: str, **kwargs: Any) -> None:
        self.cache_control = cache_control
        super().__init__(*args, **kwargs)

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == status.HTTP_200_OK:
            response.headers["Cache-Control"] = self.cache_control
        return response


def _is_reserved_path(raw_path: str) -> bool:
    normalized = raw_path.strip("/")
    if not normalized:
        return False
    if normalized in RESERVED_EXACT_PATHS:
        return True
    first_segment = normalized.split("/", 1)[0]
    return first_segment in RESERVED_PREFIXES


def mount_spa(app: FastAPI, dist_dir: Path) -> bool:
    """Monta `/assets` e o catch-all da SPA preservando rotas e 404 JSON da API."""
    dist_root = dist_dir.resolve()
    dist_root_str = os.path.normpath(str(dist_root))
    dist_root_prefix = dist_root_str if dist_root_str.endswith(os.sep) else dist_root_str + os.sep
    real_dist_root = os.path.realpath(dist_root_str)
    real_dist_prefix = real_dist_root if real_dist_root.endswith(os.sep) else real_dist_root + os.sep
    index_file = dist_root / "index.html"
    real_index_file = os.path.realpath(str(index_file))
    if not dist_root.is_dir() or not index_file.is_file():
        logger.warning(
            f"[SPA] Diretório dist da SPA indisponível ou sem index.html em '{dist_root}'. "
            "Mantendo apenas endpoints da API (modo standalone/Caddy)."
        )
        return False

    assets_dir = dist_root / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            CachedStaticFiles(directory=str(assets_dir), cache_control=ASSETS_CACHE_CONTROL),
            name="spa_assets",
        )

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_spa_fallback(full_path: str) -> FileResponse:
        if _is_reserved_path(full_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        normalized = full_path.lstrip("/")
        if normalized and "\x00" not in normalized:
            norm_candidate = os.path.normpath(os.path.join(dist_root_str, normalized))
            if norm_candidate.startswith(dist_root_prefix):
                real_candidate = os.path.realpath(norm_candidate)
                if real_candidate.startswith(real_dist_prefix) and os.path.isfile(real_candidate):
                    cache_control = (
                        INDEX_CACHE_CONTROL
                        if real_candidate == real_index_file
                        else STATIC_FILE_CACHE_CONTROL
                    )
                    return FileResponse(real_candidate, headers={"Cache-Control": cache_control})

        return FileResponse(
            index_file,
            media_type="text/html",
            headers={"Cache-Control": INDEX_CACHE_CONTROL},
        )

    logger.info(f"[SPA] Servindo frontend compilado diretamente pela API a partir de '{dist_root}'.")
    return True
