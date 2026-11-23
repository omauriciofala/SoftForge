"""Testes determinísticos do `scripts/sf-docs-release.py` (docs pós-release por release)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT_DIR / "scripts" / "sf-docs-release.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("sf_docs_release", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return _load_module()


def test_filter_release_tasks(mod) -> None:
    tasks = [
        {"code": "AAA-111", "prod_version": "v1.2.3"},
        {"code": "BBB-222", "prod_version": "v1.2.2"},
        {"code": "CCC-333", "prod_version": None},
    ]
    release = mod.filter_release_tasks(tasks, "v1.2.3")
    assert [t["code"] for t in release] == ["AAA-111"]
    assert mod.filter_release_tasks(tasks, "v9.9.9") == []


def test_map_candidates_strong_signals(mod, tmp_path: Path) -> None:
    catalog = [
        {"pt": "22-fatia-dev-tasks-e-mcp-para-ia.md", "en": "22-dev-tasks-slice-and-ai-mcp.md", "slug": "dev-tasks", "cat_pt": "x", "cat_en": "y"},
        {"pt": "25-deploy-em-producao.md", "en": "25-production-deployment.md", "slug": "deploy", "cat_pt": "x", "cat_en": "y"},
    ]
    tasks = [
        {"code": "ZZZ-999", "slice_name": "dev_tasks", "target_files": ["docs/pt-br/25-deploy-em-producao.md"]},
    ]
    candidates = mod.map_candidates(tasks, catalog, tmp_path)
    names = {c["pt"] for c in candidates}
    assert "25-deploy-em-producao.md" in names  # arquivo-alvo direto
    assert "22-fatia-dev-tasks-e-mcp-para-ia.md" in names  # slice no nome do capítulo
    assert all(c["reasons"] for c in candidates)


def test_map_candidates_ignores_generic_mentions(mod, tmp_path: Path) -> None:
    # Sem sinal forte (nem arquivo-alvo direto, nem slice no nome) => nenhum candidato.
    catalog = [{"pt": "10-fatia-auditoria-compliance.md", "en": "10-audit-and-compliance.md", "slug": "auditoria", "cat_pt": "x", "cat_en": "y"}]
    tasks = [{"code": "QQQ-000", "slice_name": "infra", "target_files": ["apps/api/src/slices/auth/models.py"]}]
    assert mod.map_candidates(tasks, catalog, tmp_path) == []


def test_build_manifest_empty(mod) -> None:
    manifest = mod.build_manifest("v0.0.0", "softforge.redepronta.com", [], "", [], "2026-01-01T00:00:00Z")
    assert manifest["task_count"] == 0
    assert manifest["candidate_count"] == 0
    assert manifest["version"] == "v0.0.0"


def test_selftest_subcommand(mod) -> None:
    assert mod.main(["selftest"]) == 0
