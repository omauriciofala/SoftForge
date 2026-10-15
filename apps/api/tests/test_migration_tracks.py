"""Duas trilhas Alembic: framework (softforge) e produto (app) evoluem sem conflito."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

API_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_DIR = API_DIR / "alembic"


def _real_script() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(API_DIR / "alembic.ini")))


def _write_rev(folder: Path, rev: str, down: str | None, label: str | None = None, depends: str | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{rev}.py").write_text(
        f"revision = {rev!r}\n"
        f"down_revision = {down!r}\n"
        f"branch_labels = {(label,) if label else None!r}\n"
        f"depends_on = {depends!r}\n"
        "def upgrade():\n    pass\n"
        "def downgrade():\n    pass\n",
        encoding="utf-8",
    )


def test_version_locations_include_both_tracks() -> None:
    script = _real_script()
    locations = {Path(p).resolve() for p in script.version_locations}
    assert (ALEMBIC_DIR / "versions").resolve() in locations
    assert (ALEMBIC_DIR / "versions_app").resolve() in locations


def test_framework_migrations_all_belong_to_softforge_track() -> None:
    script = _real_script()
    framework_head = script.get_revision("softforge@head")
    framework_revs = {r.revision for r in script.iterate_revisions(framework_head.revision, "base")}
    files_in_versions = {p.stem for p in (ALEMBIC_DIR / "versions").glob("*.py")}
    assert framework_revs == files_in_versions


def test_upstream_migration_after_app_track_keeps_independent_heads(tmp_path: Path) -> None:
    """Cenário do merge: o produto já tem a trilha app e o upstream publica uma migração nova."""
    fw, app = tmp_path / "versions", tmp_path / "versions_app"
    _write_rev(fw, "fw1", None, label="softforge")
    _write_rev(fw, "fw2", "fw1")
    _write_rev(app, "app1", None, label="app", depends="fw2")
    _write_rev(app, "app2", "app1")
    _write_rev(fw, "fw3", "fw2")  # chega via `git merge softforge-upstream/main`

    script = ScriptDirectory(str(ALEMBIC_DIR), version_locations=[str(fw), str(app)])

    assert set(script.get_heads()) == {"fw3", "app2"}
    assert script.get_revision("softforge@head").revision == "fw3"
    assert script.get_revision("app@head").revision == "app2"
    # A trilha do produto continua ancorada no framework (FKs para users/workspaces).
    assert script.get_revision("app1").dependencies == "fw2"
