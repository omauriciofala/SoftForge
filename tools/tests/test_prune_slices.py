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
    skills_dst = tmp_path / ".agents" / "skills"

    slices_dst.mkdir(parents=True)
    web_dst.mkdir(parents=True)
    versions_dst.mkdir(parents=True)
    skills_dst.mkdir(parents=True)

    for s in (*prune_slices.CORE_SLICES, *prune_slices.OPTIONAL_SLICES, "conversa"):
        (slices_dst / s).mkdir(exist_ok=True)

    for s in prune_slices.CORE_SLICES:
        (web_dst / s).mkdir(exist_ok=True)
    for feat_list in prune_slices.SLICE_WEB_FEATURES.values():
        for feat_dir in feat_list:
            (web_dst / feat_dir).mkdir(exist_ok=True)

    (skills_dst / "sf-observa").mkdir()
    (skills_dst / "sf-dev-tasks").mkdir()
    (skills_dst / "sf-pytest").mkdir()

    scripts_dst = tmp_path / "tools" / "scripts"
    scripts_dst.mkdir(parents=True, exist_ok=True)
    (scripts_dst / "dev_tasks.py").write_text("# dev_tasks\n", encoding="utf-8")
    (scripts_dst / "backfill_whatsapp_media_to_storage.py").write_text("# backfill\n", encoding="utf-8")
    (scripts_dst / "import_whatsapp_archive_history.py").write_text("# archive\n", encoding="utf-8")

    for mig in (real_root / "apps" / "api" / "alembic" / "versions").glob("*.py"):
        shutil.copy2(mig, versions_dst / mig.name)

    return tmp_path


def _extract_created_tables(code: str) -> set[str]:
    tree = ast.parse(code)
    tables: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_table"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            tables.add(node.args[0].value)
    return tables


def test_prune_minimal_keeps_only_core_and_consolidates_clean_baseline(tmp_path: Path) -> None:
    repo = _setup_mock_repo(tmp_path)
    removed = prune_slices.prune_slices(repo, keep_optional=set(), consolidate_migrations=True)

    assert set(removed) == set(prune_slices.OPTIONAL_SLICES)
    for core_slice in prune_slices.CORE_SLICES:
        assert (repo / "apps" / "api" / "src" / "slices" / core_slice).exists()
    for opt_slice in prune_slices.OPTIONAL_SLICES:
        assert not (repo / "apps" / "api" / "src" / "slices" / opt_slice).exists()
        for feat_dir in prune_slices.SLICE_WEB_FEATURES.get(opt_slice, (opt_slice,)):
            assert not (repo / "apps" / "web" / "src" / "features" / feat_dir).exists()
    assert not (repo / "apps" / "api" / "src" / "slices" / "conversa").exists()

    # Skills exclusivas do host SoftForge e de dev_tasks + scripts opcionais removidos; skills gerais mantidas
    assert not (repo / ".agents" / "skills" / "sf-observa").exists()
    assert not (repo / ".agents" / "skills" / "sf-dev-tasks").exists()
    assert not (repo / "tools" / "scripts" / "dev_tasks.py").exists()
    assert not (repo / "tools" / "scripts" / "backfill_whatsapp_media_to_storage.py").exists()
    assert not (repo / "tools" / "scripts" / "import_whatsapp_archive_history.py").exists()
    assert (repo / ".agents" / "skills" / "sf-pytest").exists()

    versions = list((repo / "apps" / "api" / "alembic" / "versions").glob("*.py"))
    assert len(versions) == 1
    assert versions[0].name == "0001_initial_baseline.py"

    baseline_code = versions[0].read_text(encoding="utf-8")
    created_tables = _extract_created_tables(baseline_code)
    for optional_table in (
        "projects",
        "billing_subscriptions",
        "whatsapp_instances",
        "dev_tasks",
        "financas_parties",
        "conversa_contacts",
        "suprimentos_materials",
        "suprimentos_justification_types",
        "tickets_items",
        "rdo_obras",
        "knowledge_documents",
        "chat_sessions",
        "ai_provider_connections",
        "ai_capability_routes",
        "ai_usage_logs",
        "ai_assistants",
        "ai_prompt_templates",
        "docs_shelves",
        "docs_books",
        "docs_pages",
        "docs_page_revisions",
        "webmail_accounts",
    ):
        assert optional_table not in created_tables
    assert "uq_webmail_account_ws_slug" not in baseline_code
    assert "uq_conversa_fav_folders_ws_slug" not in baseline_code
    for core_table in ("users", "workspaces", "pessoas_persons", "stored_files", "storage_file_module_links"):
        assert core_table in created_tables


def test_prune_selective_resolves_dependencies_and_keeps_addons(tmp_path: Path) -> None:
    repo = _setup_mock_repo(tmp_path)
    # Ao manter tickets, suprimentos deve ser incluído automaticamente por dependência de FK
    prune_slices.prune_slices(
        repo,
        keep_optional={"whatsapp", "knowledge", "tickets", "rdo"},
        consolidate_migrations=True,
    )

    assert (repo / "apps" / "api" / "src" / "slices" / "whatsapp").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "conversa").exists()
    assert (repo / "tools" / "scripts" / "backfill_whatsapp_media_to_storage.py").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "knowledge").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "tickets").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "rdo").exists()
    assert (repo / "apps" / "web" / "src" / "features" / "rdo_obras").exists()
    assert (repo / "apps" / "api" / "src" / "slices" / "suprimentos").exists()
    assert (repo / "apps" / "web" / "src" / "features" / "suprimentos_inventario").exists()
    assert not (repo / "apps" / "api" / "src" / "slices" / "billing").exists()
    assert not (repo / "apps" / "api" / "src" / "slices" / "financas").exists()

    baseline_code = (
        repo / "apps" / "api" / "alembic" / "versions" / "0001_initial_baseline.py"
    ).read_text(encoding="utf-8")
    ast.parse(baseline_code)
    assert "whatsapp" in baseline_code
    assert "knowledge_documents" in baseline_code
    assert "suprimentos_justification_types" in baseline_code
    assert "DEFAULT_SEED_TYPES" in baseline_code
    assert "tickets_items" in baseline_code
    assert "rdo_obras" in baseline_code
    assert "billing_subscriptions" not in baseline_code
