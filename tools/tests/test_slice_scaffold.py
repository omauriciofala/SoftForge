"""Testes determinísticos do gerador Fullstack `tools/scripts/slice_scaffold.py`."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from slice_scaffold import scaffold_slice  # noqa: E402


def test_scaffold_slice_generates_fullstack_backend_and_lazy_frontend(tmp_path: Path) -> None:
    """Garante geração completa Backend + Frontend (`meta.ts`, `*Api.ts`, `*View.tsx`) aderente ao `DESIGN.md`."""
    created = scaffold_slice("work_orders", root_dir=tmp_path)
    assert created is not None

    api_slice = tmp_path / "apps" / "api" / "src" / "slices" / "work_orders"
    web_slice = tmp_path / "apps" / "web" / "src" / "features" / "work_orders"

    # 1. Backend Python válido (AST)
    for py_name in ("models.py", "schemas.py", "service.py", "router.py", "mcp.py"):
        py_file = api_slice / py_name
        assert py_file.is_file(), f"Arquivo backend ausente: {py_name}"
        ast.parse(py_file.read_text(encoding="utf-8"))

    test_py = api_slice / "tests" / "test_work_orders_slice.py"
    assert test_py.is_file()
    ast.parse(test_py.read_text(encoding="utf-8"))

    # 2. Frontend `meta.ts` + `*Api.ts` + `*View.tsx` conforme Fases 2/3 e DESIGN.md
    meta_ts = web_slice / "meta.ts"
    api_ts = web_slice / "workOrderApi.ts"
    view_tsx = web_slice / "WorkOrdersView.tsx"

    assert meta_ts.is_file()
    assert api_ts.is_file()
    assert view_tsx.is_file()

    meta_text = meta_ts.read_text(encoding="utf-8")
    assert "export const FEATURE_META" in meta_text
    assert 'slug: "work-orders"' in meta_text
    assert "@tabler/icons-react" in meta_text
    assert "lucide-react" not in meta_text

    view_text = view_tsx.read_text(encoding="utf-8")
    assert 'export { FEATURE_META } from "./meta";' in view_text
    assert "<ListingHeader" in view_text
    assert "<ListingFilters" in view_text
    assert "<DataTableCard" in view_text
    assert "<ActionMenu>" in view_text
    assert '"Salvar"' in view_text
    assert "Badge" not in view_text
    assert "lucide-react" not in view_text


def test_scaffold_slice_backend_only_skips_web_dir(tmp_path: Path) -> None:
    """Modo `--backend-only` cria apenas `apps/api/src/slices/<name>`."""
    created = scaffold_slice("webhooks_log", backend_only=True, root_dir=tmp_path)
    assert created is not None
    assert (tmp_path / "apps" / "api" / "src" / "slices" / "webhooks_log" / "router.py").is_file()
    assert not (tmp_path / "apps" / "web" / "src" / "features" / "webhooks_log").exists()
