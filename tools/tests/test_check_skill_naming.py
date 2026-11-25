"""Testes automatizados do guardrail de nomenclatura de skills (`tools/scripts/check_skill_naming.py`)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_skill_naming  # noqa: E402


def _make_skill(root: Path, dirname: str, fm_name: str, desc: str, body: str = "Corpo PT-BR.\n") -> Path:
    sdir = root / ".agents" / "skills" / dirname
    sdir.mkdir(parents=True, exist_ok=True)
    skill_md = sdir / "SKILL.md"
    skill_md.write_text(
        f"---\nname: {fm_name}\ndescription: \"{desc}\"\n---\n\n# Título\n\n{body}",
        encoding="utf-8",
    )
    return skill_md


def test_validate_local_repo_accepts_valid_sf_skills(tmp_path: Path) -> None:
    _make_skill(tmp_path, "sf-pytest", "sf-pytest", "Padrão oficial de testes com Pytest no SoftForge.")
    _make_skill(tmp_path, "sf-dev-tasks", "sf-dev-tasks", "Gerencia tarefas no pipeline via dev_tasks.py.")
    (tmp_path / "AGENTS.md").write_text(
        "Use `sf-pytest` e `sf-dev-tasks`, além das rotas `/api/v1/workspaces/{id}/dev-tasks`.\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAUDE.md").write_text("Skill Canônica: `/skill sf-ponytail`.\n", encoding="utf-8")

    assert check_skill_naming.validate_local_repo(tmp_path) == []
    assert check_skill_naming.main(["--root", str(tmp_path)]) == 0


def test_validate_local_repo_flags_non_sf_slug_and_frontmatter_mismatch(tmp_path: Path) -> None:
    _make_skill(tmp_path, "pytest-skill", "outro-nome", "Use when testing Python apps.")

    errors = check_skill_naming.validate_local_repo(tmp_path)
    joined = "\n".join(errors)
    assert "sf-<nome>" in joined
    assert "diverge do diretório" in joined
    assert "aparentemente em inglês" in joined
    assert check_skill_naming.main(["--root", str(tmp_path)]) == 1


def test_validate_local_repo_flags_deprecated_slug_references(tmp_path: Path) -> None:
    _make_skill(
        tmp_path,
        "sf-seguranca-api",
        "sf-seguranca-api",
        "Segurança de API no SoftForge.",
        body="Veja também `karpathy-guidelines` e `dev-tasks`.\n",
    )
    (tmp_path / "AGENTS.md").write_text(
        "Rode /observa-softforge.redepronta.com antes.\n",
        encoding="utf-8",
    )

    errors = check_skill_naming.validate_local_repo(tmp_path)
    joined = "\n".join(errors)
    assert "karpathy-guidelines" in joined
    assert "dev-tasks" in joined
    assert "observa-softforge" in joined


def test_validate_hub_items_enforces_sf_private_and_preserves_public_vitrine() -> None:
    valid_items = [
        {"slug": "super-grill-me-pt-br", "is_public": True},
        {"slug": "swiss-design-pt-br", "is_public": True},
        {"slug": "sf-ops", "is_public": False},
        {"slug": "sf-ponytail", "is_public": False},
    ]
    assert check_skill_naming.validate_hub_items(valid_items) == []

    broken_items = [
        {"slug": "super-grill-me-pt-br", "is_public": True},
        {"slug": "code-review", "is_public": False},
        {"slug": "tdd", "is_public": False},
    ]
    errors = check_skill_naming.validate_hub_items(broken_items)
    joined = "\n".join(errors)
    assert "swiss-design-pt-br" in joined
    assert "code-review" in joined
    assert "'tdd'" in joined
