"""Testes determinísticos do `scripts/sf-docs-release.py` (docs pós-release via App Docs / MCP)."""
from __future__ import annotations

import importlib.util
import json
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


def test_load_chapter_catalog_has_33_guides(mod) -> None:
    catalog = mod.load_chapter_catalog()
    assert len(catalog) == 33
    assert any(item["slug"] == "inicio-rapido" for item in catalog)


def test_map_candidates_strong_signals(mod, tmp_path: Path) -> None:
    catalog = [
        {"pt": "22-fatia-dev-tasks-e-mcp-para-ia.md", "slug": "dev-tasks-e-mcp", "cat_pt": "IA", "title": "DevTasks"},
        {"pt": "25-deploy-em-producao.md", "slug": "deploy-em-producao", "cat_pt": "Arq", "title": "Deploy"},
    ]
    tasks = [
        {"code": "ZZZ-999", "slice_name": "dev_tasks", "target_files": ["25-deploy-em-producao.md"]},
    ]
    candidates = mod.map_candidates(tasks, catalog, tmp_path)
    slugs = {c["slug"] for c in candidates}
    assert "deploy-em-producao" in slugs
    assert "dev-tasks-e-mcp" in slugs
    assert all(c["reasons"] for c in candidates)


def test_map_candidates_ignores_generic_mentions(mod, tmp_path: Path) -> None:
    catalog = [
        {"pt": "10-fatia-auditoria-compliance.md", "slug": "auditoria-e-compliance", "cat_pt": "Core", "title": "Auditoria"},
    ]
    tasks = [{"code": "QQQ-000", "slice_name": "infra", "target_files": ["apps/api/src/slices/auth/models.py"]}]
    assert mod.map_candidates(tasks, catalog, tmp_path) == []


def test_build_manifest_empty(mod) -> None:
    manifest = mod.build_manifest("v0.0.0", "sf.redepronta.com", [], "", [], "2026-01-01T00:00:00Z")
    assert manifest["task_count"] == 0
    assert manifest["candidate_count"] == 0
    assert manifest["version"] == "v0.0.0"
    assert manifest["target_book_slug"] == "manual-do-desenvolvedor"


def test_selftest_subcommand(mod) -> None:
    assert mod.main(["selftest"]) == 0


class _FakeCli:
    """Simula o DevTasks e o git, registrando os subcomandos chamados."""

    def __init__(self) -> None:
        self.tasks: list[dict] = []
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> tuple[int, str, str]:
        if cmd[0] == "git":
            return 0, "abc1234" if "rev-parse" in cmd else "", ""
        args = cmd[2:]
        self.calls.append(args)
        if args[0] == "list":
            return 0, json.dumps({"tasks": self.tasks}), ""
        if args[0] == "create":
            assert args[args.index("--initial-status") + 1] in ("draft", "new")
            self.tasks.append({"code": "DOC-222", "title": args[args.index("--title") + 1], "status": "new"})
            return 0, json.dumps(self.tasks[-1]), ""
        task = next(t for t in self.tasks if t["code"] == args[1])
        if args[0] == "submit" and "--commit" not in args:
            return 1, "", "Informe o dev_commit_sha"
        task["status"] = {"claim": "in_progress", "submit": "review", "approve": "completed"}.get(
            args[0], task["status"]
        )
        return 0, json.dumps(task), ""

    def count(self, name: str) -> int:
        return sum(1 for call in self.calls if call[0] == name)


@pytest.fixture
def cli(mod, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _FakeCli:
    fake = _FakeCli()
    monkeypatch.setattr(mod, "_run", fake)
    monkeypatch.setattr(mod, "STAGING_ROOT", tmp_path)
    return fake


def test_with_task_creates_single_task_and_apply_completes(mod, cli: _FakeCli, tmp_path: Path) -> None:
    manifest_path = tmp_path / "v1.2.3" / "manifest.json"
    prepare = ["prepare", "--version", "v1.2.3"]

    assert mod.main([*prepare, "--with-task"]) == 0
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["doc_task_code"] == "DOC-222"

    assert mod.main(prepare) == 0  # sem --with-task também preserva o vínculo
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["doc_task_code"] == "DOC-222"

    manifest_path.unlink()  # manifest perdido: reaproveita pelo título
    assert mod.main([*prepare, "--with-task"]) == 0
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["doc_task_code"] == "DOC-222"
    assert cli.count("create") == 1

    assert mod.main(["apply", "--version", "v1.2.3"]) == 0
    assert cli.tasks[0]["status"] == "completed"
    assert mod.main(["apply", "--version", "v1.2.3"]) == 0
    assert (cli.count("submit"), cli.count("approve")) == (1, 1)


def test_prepare_without_flag_does_not_create_task(mod, cli: _FakeCli) -> None:
    assert mod.main(["prepare", "--version", "v1.2.3"]) == 0
    assert mod.main(["prepare", "--version", "v1.2.3", "--with-task", "--dry-run"]) == 0
    assert cli.count("create") == 0


def test_seed_change_points_only_to_changed_page(mod) -> None:
    catalog = mod.load_chapter_catalog()
    before = json.dumps({"pages": [{"slug": "inicio-rapido", "content_md": "a"}, {"slug": "rate-limiting"}]})
    after = json.dumps({"pages": [{"slug": "inicio-rapido", "content_md": "b"}, {"slug": "rate-limiting"}]})
    assert [c["slug"] for c in mod.map_seed_changes(before, after, catalog)] == ["inicio-rapido"]
    assert mod.map_seed_changes("", after, catalog) == []


def test_resolve_release_ref_sha_falls_back_to_root_tag(mod, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def _fake_git(*args: str) -> str:
        calls.append(args)
        if args[-1] == "v2.0.22^{commit}":
            return ""
        if args[-1] == "v2.0^{commit}":
            return "f6af244"
        return ""

    monkeypatch.setattr(mod, "_git", _fake_git)
    assert mod.resolve_release_ref_sha("v2.0.22") == "f6af244"
    assert ("rev-parse", "--short", "v2.0.22^{commit}") in calls
    assert ("rev-parse", "--short", "v2.0^{commit}") in calls

