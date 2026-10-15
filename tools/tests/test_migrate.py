"""Argumentos de `alembic revision` gerados pelo migrate.py para cada trilha."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import migrate  # noqa: E402


def test_framework_revision_chains_on_softforge_track() -> None:
    args = migrate.revision_args("add x", app=False, app_track_exists=False, framework_head=None)
    assert args == ["revision", "--autogenerate", "-m", "add x", "--head", "softforge@head"]


def test_first_app_revision_creates_branch_anchored_on_framework_head() -> None:
    args = migrate.revision_args(
        "add invoices", app=True, app_track_exists=False, framework_head="0015_x", app_version_path="/abs/versions_app"
    )
    assert args[args.index("--head") + 1] == "base"
    assert args[args.index("--branch-label") + 1] == "app"
    assert args[args.index("--version-path") + 1] == "/abs/versions_app"
    assert args[args.index("--depends-on") + 1] == "0015_x"


def test_next_app_revisions_chain_on_app_track() -> None:
    args = migrate.revision_args("add y", app=True, app_track_exists=True, framework_head=None)
    assert args[-2:] == ["--head", "app@head"]
    assert "--branch-label" not in args


def test_first_app_revision_requires_framework_head() -> None:
    with pytest.raises(ValueError, match="softforge"):
        migrate.revision_args("x", app=True, app_track_exists=False, framework_head=None)
