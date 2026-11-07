#!/usr/bin/env python3
"""SoftForge — Podador Modular de Fatias Opcionais e Consolidador de Baseline (`prune_slices.py`).

Permite que novos projetos gerados a partir do SoftForge (modo Boilerplate / Fork Independente)
escolham exatamente quais fatias opcionais desejam manter (`whatsapp`, `billing`, `knowledge`,
`projects`, `dev_tasks`), removendo o código backend/frontend das fatias descartadas e
regerando uma migração única `0001_initial_baseline.py` limpa.
"""

from __future__ import annotations

import argparse
import ast
import re
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

CORE_SLICES: tuple[str, ...] = (
    "auth",
    "workspaces",
    "audit",
    "storage",
    "notifications",
    "apikeys",
    "webhooks",
    "themes",
    "feature_flags",
    "mcp",
)

OPTIONAL_SLICES: tuple[str, ...] = (
    "ai_chat",
    "projects",
    "dev_tasks",
    "knowledge",
    "whatsapp",
    "billing",
)

APP_OPTIONAL_SLICES: dict[str, tuple[str, ...]] = {
    "core": (
        "ai_chat",
        "projects",
        "dev_tasks",
        "knowledge",
        "billing",
    ),
    "conversa": (
        "whatsapp",
    ),
}

# Mapeamento das migrações originais do SoftForge por fatia opcional
MIGRATION_SLICE_MAP: dict[str, str] = {
    "0002_add_billing_subscriptions": "billing",
    "0012_add_dev_tasks": "dev_tasks",
    "0013_add_whatsapp_slice": "whatsapp",
    "0014_add_whatsapp_media_and_conversations": "whatsapp",
    "0016_add_knowledge_slice_and_pgvector": "knowledge",
    "0020_add_ai_chat_slice": "ai_chat",
    "0022_add_conversa_phase2_slices": "whatsapp",
    "0023_add_conversa_phase3_slices": "whatsapp",
}


def get_root_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def list_slices(root_dir: Path) -> None:
    slices_dir = root_dir / "apps" / "api" / "src" / "slices"
    web_dir = root_dir / "apps" / "web" / "src" / "features"

    print("=" * 65)
    print("SoftForge — Catálogo de Fatias (Core Fundacional vs. Add-ons)")
    print("=" * 65)
    print("\n[NÚCLEO FUNDACIONAL — Sempre Mantido]:")
    for s in CORE_SLICES:
        api_ok = (slices_dir / s).exists()
        print(f"  - {s:<18} [{'PRESENTE' if api_ok else 'AUSENTE'}]")

    print("\n[FATIAS OPCIONAIS — Selecionáveis no Bootstrap]:")
    for s in OPTIONAL_SLICES:
        api_ok = (slices_dir / s).exists()
        web_ok = (web_dir / s).exists()
        status = "ATIVA (API + Web)" if (api_ok and web_ok) else ("PARCIAL" if api_ok else "REMOVIDA")
        print(f"  - {s:<18} [{status}]")
    print("=" * 65)


def _strip_projects_from_0001(source: str) -> str:
    """Remove a criação/drop das tabelas `projects` e `tasks` da 0001 quando `projects` é podada."""
    source = re.sub(
        r"    # 5\. Tabela projects.*?(?=\ndef downgrade)",
        "\n\n",
        source,
        flags=re.DOTALL,
    )
    source = source.replace('    op.drop_table("tasks")\n', "")
    source = source.replace('    op.drop_table("projects")\n', "")
    return source


def _extract_function_body(py_source: str, func_name: str) -> list[str]:
    """Extrai as linhas internas de `def upgrade()` ou `def downgrade()` usando AST."""
    tree = ast.parse(py_source)
    lines = py_source.splitlines()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            if not node.body:
                return []
            start_line = node.body[0].lineno - 1
            end_line = node.body[-1].end_lineno or len(lines)
            return lines[start_line:end_line]
    return []


def consolidate_baseline_migration(root_dir: Path, kept_optional: set[str]) -> Path:
    """Consolida as migrações mantidas em uma única `0001_initial_baseline.py` limpa."""
    versions_dir = root_dir / "apps" / "api" / "alembic" / "versions"
    migration_files = sorted(versions_dir.glob("*.py"), key=lambda p: p.name)

    upgrade_blocks: list[str] = []
    downgrade_blocks: list[str] = []

    for mig_file in migration_files:
        stem = mig_file.stem
        owner_slice = MIGRATION_SLICE_MAP.get(stem)
        if owner_slice and owner_slice not in kept_optional:
            mig_file.unlink()
            continue

        content = mig_file.read_text(encoding="utf-8")
        if stem == "0001_initial_baseline" and "projects" not in kept_optional:
            content = _strip_projects_from_0001(content)

        up_lines = _extract_function_body(content, "upgrade")
        down_lines = _extract_function_body(content, "downgrade")

        if up_lines:
            upgrade_blocks.append(f"    # --- Origem: {stem} ---\n" + "\n".join(up_lines))
        if down_lines:
            downgrade_blocks.insert(0, f"    # --- Reversão: {stem} ---\n" + "\n".join(down_lines))

        if stem != "0001_initial_baseline":
            mig_file.unlink()

    consolidated_upgrade = "\n\n".join(upgrade_blocks) if upgrade_blocks else "    pass"
    consolidated_downgrade = "\n\n".join(downgrade_blocks) if downgrade_blocks else "    pass"

    baseline_path = versions_dir / "0001_initial_baseline.py"
    baseline_code = f'''"""Initial consolidated baseline migration for SoftForge derivative project.

Revision ID: 0001_initial_baseline
Revises:
Create Date: 2026-10-23 00:00:00.000000
Kept Optional Slices: {", ".join(sorted(kept_optional)) or "none (core only)"}
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = ("softforge",)
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
{consolidated_upgrade}


def downgrade() -> None:
{consolidated_downgrade}
'''
    baseline_path.write_text(baseline_code, encoding="utf-8")
    return baseline_path


def prune_slices(
    root_dir: Path,
    keep_optional: set[str],
    consolidate_migrations: bool = True,
    dry_run: bool = False,
) -> list[str]:
    to_remove = [s for s in OPTIONAL_SLICES if s not in keep_optional]
    slices_dir = root_dir / "apps" / "api" / "src" / "slices"
    web_features_dir = root_dir / "apps" / "web" / "src" / "features"

    print("=" * 65)
    print(f"SoftForge — Poda Modular de Fatias (dry_run={dry_run})")
    print(f"  Mantendo opcionais : {sorted(keep_optional) or ['(nenhuma — apenas Core)']}")
    print(f"  Removendo opcionais: {to_remove or ['(nenhuma)']}")
    print("=" * 65)

    removed: list[str] = []
    for slice_name in to_remove:
        api_target = slices_dir / slice_name
        web_target = web_features_dir / slice_name

        if api_target.exists():
            print(f"[-] Removendo fatia backend : {api_target.relative_to(root_dir)}")
            if not dry_run:
                shutil.rmtree(api_target)
            removed.append(slice_name)

        if web_target.exists():
            print(f"[-] Removendo feature web   : {web_target.relative_to(root_dir)}")
            if not dry_run:
                shutil.rmtree(web_target)

        if slice_name == "whatsapp":
            wa_service = root_dir / "services" / "whatsapp-gateway"
            if wa_service.exists():
                print(f"[-] Removendo microsserviço : {wa_service.relative_to(root_dir)}")
                if not dry_run:
                    shutil.rmtree(wa_service)
            conversa_api = slices_dir / "conversa"
            if conversa_api.exists():
                print(f"[-] Removendo fatia backend : {conversa_api.relative_to(root_dir)}")
                if not dry_run:
                    shutil.rmtree(conversa_api)
            for conv_feat in (
                "conversa_inbox",
                "conversa_groups",
                "conversa_social",
                "conversa_contacts",
                "conversa_channels",
                "conversa_pipeline",
                "conversa_bookings",
                "conversa_agent",
                "conversa_results",
            ):
                conv_web = web_features_dir / conv_feat
                if conv_web.exists():
                    print(f"[-] Removendo feature web   : {conv_web.relative_to(root_dir)}")
                    if not dry_run:
                        shutil.rmtree(conv_web)

        if slice_name == "dev_tasks":
            dev_tasks_script = root_dir / "tools" / "scripts" / "dev_tasks.py"
            if dev_tasks_script.exists():
                print(f"[-] Removendo script CLI    : {dev_tasks_script.relative_to(root_dir)}")
                if not dry_run:
                    dev_tasks_script.unlink()

    if consolidate_migrations and not dry_run:
        baseline_path = consolidate_baseline_migration(root_dir, keep_optional)
        print(f"[+] Baseline consolidada gerada em: {baseline_path.relative_to(root_dir)}")

    return removed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SoftForge — Selecionador de Fatias Opcionais e Gerador de Baseline Limpa"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Lista as fatias fundacionais (Core) e opcionais (Add-ons) do projeto",
    )
    parser.add_argument(
        "--keep",
        type=str,
        default=None,
        help="Lista separada por vírgula de fatias opcionais a manter (ex: whatsapp,knowledge,billing)",
    )
    parser.add_argument(
        "--keep-apps",
        type=str,
        default=None,
        help="Lista separada por vírgula de Apps opcionais a manter (ex: core,conversa)",
    )
    parser.add_argument(
        "--minimal",
        action="store_true",
        help="Remove todas as 5 fatias opcionais, mantendo apenas as 9 fatias Core",
    )
    parser.add_argument(
        "--no-consolidate-migrations",
        action="store_true",
        help="Não consolida as migrações do Alembic em uma única 0001_initial_baseline.py",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Apenas simula o que seria removido sem alterar arquivos",
    )

    args = parser.parse_args()
    root_dir = get_root_dir()

    if args.list:
        list_slices(root_dir)
        return

    if args.minimal:
        keep_set: set[str] = set()
    elif args.keep_apps is not None:
        raw_apps = [item.strip().lower() for item in args.keep_apps.split(",") if item.strip()]
        invalid_apps = [a for a in raw_apps if a not in APP_OPTIONAL_SLICES]
        if invalid_apps:
            print(
                f"[ERRO] Apps desconhecidos: {invalid_apps}. Opções válidas: {tuple(APP_OPTIONAL_SLICES.keys())}"
            )
            sys.exit(1)
        keep_set = {s for a in raw_apps for s in APP_OPTIONAL_SLICES[a]}
    elif args.keep is not None:
        raw_items = [item.strip().lower() for item in args.keep.split(",") if item.strip()]
        invalid = [item for item in raw_items if item not in OPTIONAL_SLICES]
        if invalid:
            print(
                f"[ERRO] Fatias opcionais desconhecidas: {invalid}. Opções válidas: {OPTIONAL_SLICES}"
            )
            sys.exit(1)
        keep_set = set(raw_items)
    else:
        parser.print_help()
        sys.exit(1)

    prune_slices(
        root_dir,
        keep_optional=keep_set,
        consolidate_migrations=not args.no_consolidate_migrations,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
