"""Testes automatizados do podador modular de fatias (`tools/scripts/prune_slices.py`)."""

from __future__ import annotations

import ast
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import prune_slices  # noqa: E402


def _setup_mock_repo(tmp_path: Path) -> Path:
    real_root = prune_slices.get_root_dir()
    slices_dst = tmp_path / "apps" / "api" / "src" / "slices"
    web_dst = tmp_path / "apps" / "web" / "src" / "features"
    versions_dst = tmp_path / "apps" / "api" / "alembic" / "versions"

    slices_dst.mkdir(parents=True)
    web_dst.mkdir(parents=True)
    versions_dst.mkdir(parents=True)

    for s in (*prune_slices.CORE_SLICES, *prune_slices.OPTIONAL_SLICES):
        (slices_dst / s).mkdir()
        (web_dst / s).mkdir()

    for mig in (real_root / "apps" / "api" / "alembic" / "versions").glob("*.py"):
        shutil.copy2(mig, versions_dst / mig.name)

    return tmp_path


def test_prune_minimal_keeps_only_core_and_consolidates_baseline(tmp_path: Path) -> None:
    repo = _setup_mock_repo(tmp_path)
    removed = prune_slices.prune_slices(repo, keep_optional=set(), consolidate_migrations=True)

    assert set(removed) == set(prune_slices.OPTIONAL_SLICES)
    for core_slice in prune_slices.CORE_SLICES:
        assert (repo / "apps" / "api" / "src" / "slices" / core_slice).exists()
    for opt_slice in prune_slices.OPTIONAL_SLICES:
        assert not (repo / "apps" / "api" / "src" / "slices" / opt_slice).exists()
        assert not (repo / "apps" / "web" / "src" / "features" / opt_slice).exists()

    versions = list((repo / "apps" / "api" / "alembic" / "versions").glob("*.py"))
    assert len(versions) == 1
    assert versions[0].name == "0001_initial_baseline.py"

    baseline_code = versions[0].read_text(encoding="utf-8")
    ast.parse(baseline_code)
    assert '"projects"' not in baseline_code
    assert '"billing_subscriptions"' not in baseline_code
    assert '"whatsapp_instances"' not in baseline_code
    assert '"users"' in baseline_code
    assert '"workspaces"' in baseline_code
    assert '"stored_files"' in baseline_code


def test_prune_selective_keeps_requested_addons(tmp_path: Path) -> None:
    repo = _setup_mock_repo(tmp_path)
    prune_slices.prune_slices(
        repo, keep_optional={"whatsapp", "knowledge"}, consolidate_migrations=True
    )

    assert (repo / "apps" / "api" / "src" / "slices" / "whatsapp").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "knowledge").exists()
    assert not (repo / "apps" / "api" / "src" / "slices" / "billing").exists()

    baseline_code = (
        repo / "apps" / "api" / "alembic" / "versions" / "0001_initial_baseline.py"
    ).read_text(encoding="utf-8")
    ast.parse(baseline_code)
    assert "whatsapp" in baseline_code
    assert "knowledge_documents" in baseline_code
    assert "billing_subscriptions" not in baseline_code
