"""Auto-descoberta de slices: framework (src/slices) + produto (src/app_slices)."""

from pathlib import Path

import pytest

from src.core.discovery import BASE_DIR, discover_extra_routers, discover_routers
from src.main import app


def _write_slice(root: Path, package: str, name: str, prefix: str) -> None:
    slice_dir = root.joinpath(*package.split("."), name)
    slice_dir.mkdir(parents=True)
    for pkg_dir in [root.joinpath(*package.split(".")[: i + 1]) for i in range(len(package.split(".")))]:
        (pkg_dir / "__init__.py").touch()
    (slice_dir / "__init__.py").touch()
    (slice_dir / "router.py").write_text(
        "from fastapi import APIRouter\n"
        f"router = APIRouter(prefix='/{prefix}')\n"
        "@router.get('/ping')\n"
        "def ping() -> dict[str, str]:\n"
        f"    return {{'slice': '{name}'}}\n",
        encoding="utf-8",
    )


def _iter_route_paths(routes, prefix: str = "") -> list[str]:
    """Coleta todos os caminhos de rota recursivamente.

    FastAPI >= 0.115 representa include_router como _IncludedRouter com include_context.prefix;
    navegamos até as rotas reais via original_router.routes preservando o prefixo.
    """
    paths: list[str] = []
    for route in routes:
        if hasattr(route, "path"):
            paths.append(f"{prefix}{route.path}")
        inc_ctx = getattr(route, "include_context", None)
        sub_prefix = f"{prefix}{getattr(inc_ctx, 'prefix', '')}" if inc_ctx is not None else prefix
        for attr in ("original_router",):
            nested = getattr(route, attr, None)
            if nested is not None:
                paths.extend(_iter_route_paths(getattr(nested, "routes", []), prefix=sub_prefix))
    return paths


def test_every_framework_slice_router_is_registered() -> None:
    slice_routers = sorted(p.parent.name for p in (BASE_DIR / "src" / "slices").glob("*/router.py"))
    registered = {path for router in discover_routers() for path in _iter_route_paths(router.routes)}
    openapi_paths = set(app.openapi()["paths"])

    assert len(discover_routers()) == len(slice_routers)
    # Entrada sem senha: só existe na stack de desenvolvimento e fica fora do contrato público.
    dev_only = {path for path in registered if path.startswith("/auth/dev/")}
    assert dev_only == {"/auth/dev/users", "/auth/dev/login"}
    assert not any(f"/api/v1{path}" in openapi_paths for path in dev_only)

    for path in registered - dev_only:
        assert f"/api/v1{path}" in openapi_paths or path.endswith("/ws")

    for extra_prefix, extra_router in discover_extra_routers():
        for path in _iter_route_paths(extra_router.routes):
            assert f"{extra_prefix}{path}" in openapi_paths or path.endswith("/ws")


def test_product_slices_are_discovered_after_framework(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(tmp_path))
    _write_slice(tmp_path, "disc_fw.slices", "billing", "fw-billing")
    _write_slice(tmp_path, "disc_app.app_slices", "invoices", "invoices")

    routers = discover_routers(packages=("disc_fw.slices", "disc_app.app_slices"), base_dir=tmp_path)

    assert [r.prefix for r in routers] == ["/fw-billing", "/invoices"]


def test_slice_name_collision_between_framework_and_product_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(tmp_path))
    _write_slice(tmp_path, "coll_fw.slices", "billing", "a")
    _write_slice(tmp_path, "coll_app.app_slices", "billing", "b")

    with pytest.raises(RuntimeError, match="Slice 'billing' existe"):
        discover_routers(packages=("coll_fw.slices", "coll_app.app_slices"), base_dir=tmp_path)
