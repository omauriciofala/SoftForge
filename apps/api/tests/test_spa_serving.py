"""Testes para o fallback SPA servido diretamente pela API FastAPI (`src.core.spa`)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from src.core.errors import register_exception_handlers
from src.core.middleware import SecurityHeadersMiddleware
from src.core.spa import ASSETS_CACHE_CONTROL, INDEX_CACHE_CONTROL, STATIC_FILE_CACHE_CONTROL, mount_spa


def _build_spa_app(dist_dir: Path) -> tuple[FastAPI, bool]:
    test_app = FastAPI(docs_url="/docs", redoc_url="/redoc", openapi_url="/api/v1/openapi.json")
    register_exception_handlers(test_app)
    test_app.add_middleware(SecurityHeadersMiddleware)

    api_router = APIRouter(prefix="/api/v1")

    @api_router.get("/ping")
    async def ping() -> dict[str, str]:
        return {"pong": "ok"}

    test_app.include_router(api_router)

    @test_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "healthy"}

    @test_app.post("/mcp")
    async def mcp_root() -> dict[str, str]:
        return {"jsonrpc": "2.0"}

    @test_app.get("/s/{token}")
    async def short_share(token: str) -> dict[str, str]:
        return {"token": token}

    mounted = mount_spa(test_app, dist_dir)
    return test_app, mounted


def _create_dist(tmp_path: Path) -> Path:
    dist_dir = tmp_path / "web_dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body><div id=\"root\"></div></body></html>",
        encoding="utf-8",
    )
    (dist_dir / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    (assets_dir / "app-123456.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")
    return dist_dir


@pytest.mark.asyncio
async def test_spa_root_deep_links_assets_and_static_files(tmp_path: Path) -> None:
    dist_dir = _create_dist(tmp_path)
    app, mounted = _build_spa_app(dist_dir)
    assert mounted is True

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        root_res = await client.get("/")
        assert root_res.status_code == 200
        assert '<div id="root"></div>' in root_res.text
        assert root_res.headers.get("cache-control") == INDEX_CACHE_CONTROL
        assert "microphone=(self)" in root_res.headers.get("permissions-policy", "")

        head_res = await client.head("/")
        assert head_res.status_code == 200
        assert head_res.headers.get("cache-control") == INDEX_CACHE_CONTROL

        for deep_path in ("/ia/tarefas", "/crm/inbox", "/design/botoes-acoes", "/docs/inicio-rapido"):
            deep_res = await client.get(deep_path)
            assert deep_res.status_code == 200
            assert '<div id="root"></div>' in deep_res.text
            assert deep_res.headers.get("cache-control") == INDEX_CACHE_CONTROL

        robots_res = await client.get("/robots.txt")
        assert robots_res.status_code == 200
        assert "User-agent: *" in robots_res.text
        assert robots_res.headers.get("cache-control") == STATIC_FILE_CACHE_CONTROL

        asset_res = await client.get("/assets/app-123456.js")
        assert asset_res.status_code == 200
        assert "console.log('ok');" in asset_res.text
        assert asset_res.headers.get("cache-control") == ASSETS_CACHE_CONTROL

        traversal_res = await client.get("/%2e%2e/secret.txt")
        assert traversal_res.status_code == 200
        assert "TOP_SECRET" not in traversal_res.text
        assert '<div id="root"></div>' in traversal_res.text


@pytest.mark.asyncio
async def test_spa_preserves_reserved_routes_and_json_404(tmp_path: Path) -> None:
    dist_dir = _create_dist(tmp_path)
    app, mounted = _build_spa_app(dist_dir)
    assert mounted is True

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).json() == {"status": "healthy"}
        assert (await client.get("/api/v1/ping")).json() == {"pong": "ok"}
        assert (await client.post("/mcp")).json() == {"jsonrpc": "2.0"}
        assert (await client.get("/s/abc123")).json() == {"token": "abc123"}
        assert (await client.get("/docs")).status_code == 200
        assert (await client.get("/redoc")).status_code == 200

        for missing_path in (
            "/api/v1/__nao_existe__",
            "/api/wa/inexistente",
            "/mcp/inexistente/extra",
            "/s/token-invalido/extra",
            "/openapi.json",
            "/assets/inexistente.js",
        ):
            res = await client.get(missing_path)
            assert res.status_code == 404
            assert "application/json" in res.headers.get("content-type", "")
            assert '<div id="root"></div>' not in res.text


def test_mount_spa_returns_false_when_dist_missing(tmp_path: Path) -> None:
    app = FastAPI()
    assert mount_spa(app, tmp_path / "missing_dist") is False
