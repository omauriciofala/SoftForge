#!/usr/bin/env python3
"""SoftForge — Podador Modular de Fatias Opcionais e Consolidador de Baseline (`prune_slices.py`).

Permite que novos projetos gerados a partir do SoftForge (modo Boilerplate / Fork Independente)
escolham exatamente quais fatias/Apps opcionais desejam manter, removendo o código backend/frontend
das fatias descartadas, limpando skills exclusivas do host SoftForge e regerando uma migração única
`0001_initial_baseline.py` limpa e 100% compatível com o Deletion Test (ADR-0007).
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
    "pessoas",
    "profile",
    "brasilapi",
    "audit",
    "storage",
    "notifications",
    "apikeys",
    "webhooks",
    "themes",
    "feature_flags",
    "mcp",
)

CORE_FRONTEND_FEATURES: tuple[str, ...] = (
    "apikeys",
    "audit",
    "auth",
    "brasilapi",
    "company",
    "dashboard",
    "design_system",
    "mcp",
    "members",
    "notifications",
    "pessoas_clientes",
    "pessoas_colaboradores",
    "pessoas_contatos",
    "pessoas_fornecedores",
    "pessoas_grupos",
    "pessoas_todas",
    "profile",
    "startpage",
    "storage",
    "themes",
    "webhooks",
    "workspaces",
)

OPTIONAL_SLICES: tuple[str, ...] = (
    "ai_chat",
    "ai_providers",
    "ai_assistants",
    "projects",
    "dev_tasks",
    "terminal",
    "skills",
    "docs",
    "knowledge",
    "whatsapp",
    "webmail",
    "toolbox",
    "billing",
    "financas",
    "suprimentos",
    "tickets",
    "rdo",
    "carroz",
    "design_studio",
)

# Aliases aceitos em --keep (ex.: --keep conversa mapeia para whatsapp)
OPTIONAL_SLICE_ALIASES: dict[str, str] = {
    "conversa": "whatsapp",
    "email": "webmail",
    "mail": "webmail",
    "tools": "toolbox",
}

# Dependências entre fatias opcionais (ex.: tickets possui FK para suprimentos_depots)
SLICE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "tickets": ("suprimentos",),
    "ai_assistants": ("ai_providers",),
    "ai_chat": ("ai_providers", "ai_assistants"),
}

APP_OPTIONAL_SLICES: dict[str, tuple[str, ...]] = {
    "core": (
        "ai_chat",
    ),
    "conta": (
        "billing",
    ),
    "agentico": (
        "projects",
        "dev_tasks",
        "ai_providers",
        "ai_assistants",
        "terminal",
        "skills",
        "knowledge",
    ),
    "conversa": (
        "whatsapp",
    ),
    "email": (
        "webmail",
    ),
    "financas": (
        "financas",
    ),
    "suprimentos": (
        "suprimentos",
    ),
    "tickets": (
        "tickets",
        "suprimentos",
        "rdo",
    ),
    "docs": (
        "docs",
    ),
    "toolbox": (
        "toolbox",
    ),
    "carroz": (
        "carroz",
    ),
}

# Pastas de frontend (apps/web/src/features/*) associadas a cada fatia opcional
SLICE_WEB_FEATURES: dict[str, tuple[str, ...]] = {
    "ai_chat": ("ai_chat",),
    "ai_providers": ("ai_providers",),
    "ai_assistants": ("ai_assistants", "ai_prompts"),
    "projects": ("projects",),
    "dev_tasks": ("dev_tasks", "solicitacoes"),
    "terminal": ("terminal",),
    "skills": ("skills",),
    "docs": ("docs",),
    "knowledge": ("knowledge",),
    "billing": ("billing",),
    "webmail": ("webmail",),
    "toolbox": ("toolbox",),
    "carroz": ("carroz",),
    "design_studio": ("design_mode", "design_prototypes"),
    "whatsapp": (
        "whatsapp",
        "conversa_inbox",
        "conversa_conversas",
        "conversa_groups",
        "conversa_social",
        "conversa_contacts",
        "conversa_pipeline",
        "conversa_bookings",
        "conversa_agent",
        "conversa_results",
    ),
    "financas": (
        "financas_accounts",
        "financas_cash_flow",
        "financas_categories",
        "financas_cost_centers",
        "financas_entries",
        "financas_overview",
        "financas_payables",
        "financas_receivables",
        "financas_statement",
    ),
    "suprimentos": (
        "suprimentos_aplicacoes",
        "suprimentos_auditoria_rfo",
        "suprimentos_departamentos",
        "suprimentos_depositos",
        "suprimentos_inventario",
        "suprimentos_materiais",
        "suprimentos_movimentacoes",
        "suprimentos_saldos",
        "suprimentos_seriais",
        "suprimentos_servicos",
        "suprimentos_tipos_justificativa",
        "suprimentos_tipos_movimentacao",
        "suprimentos_unidades",
    ),
    "tickets": (
        "tickets_acionamentos",
        "tickets_canais_sla",
        "tickets_categorias",
        "tickets_chamados",
        "tickets_pops",
        "tickets_segmentos",
        "tickets_status",
        "tickets_tarefas",
        "tickets_templates",
    ),
    "rdo": ("rdo_obras",),
}

# Mapeamento das migrações do SoftForge pertencentes a fatias opcionais
MIGRATION_SLICE_MAP: dict[str, str] = {
    "0002_add_billing_subscriptions": "billing",
    "0012_add_dev_tasks": "dev_tasks",
    "0013_add_whatsapp_slice": "whatsapp",
    "0014_add_whatsapp_media_and_conversations": "whatsapp",
    "0016_add_knowledge_slice_and_pgvector": "knowledge",
    "0018_add_dev_task_number_and_slice": "dev_tasks",
    "0020_add_ai_chat_slice": "ai_chat",
    "0022_add_conversa_phase2_slices": "whatsapp",
    "0023_add_conversa_phase3_slices": "whatsapp",
    "0024_add_financas_app_slices": "financas",
    "0026_add_suprimentos_app_slices": "suprimentos",
    "0027_add_tickets_app_slices": "tickets",
    "0038_add_suprimentos_justification_types": "suprimentos",
    "0041_whatsapp_api_hub_and_webhooks": "whatsapp",
    "0042_conversa_thread_session_timestamps": "whatsapp",
    "0043_whatsapp_engine_objectives_and_pending_media": "whatsapp",
    "0045_add_conversa_contact_person_link": "whatsapp",
    "0046_add_conversa_thread_code": "whatsapp",
    "0047_add_whatsapp_instance_settings_json": "whatsapp",
    "0048_add_conversa_quoted_message_fields": "whatsapp",
    "0049_reconcile_and_auto_resolve_72h_conversations": "whatsapp",
    "0050_repair_bulk_message_timestamps_and_resolve_72h": "whatsapp",
    "0051_add_skills_hub_slice": "skills",
    "0052_add_skill_articles_blog": "skills",
    "0053_add_dev_task_code_and_session_link": "dev_tasks",
    "0054_add_webmail_stalwart_slice": "webmail",
    "0055_mature_dev_tasks_5stage_pipeline_and_subtasks": "dev_tasks",
    "0056_add_webmail_user_smtp_config": "webmail",
    "0057_add_ai_architecture_catalog_assistants_transcription": "ai_providers",
    "0058_evolve_projects_agentic_hub_drop_legacy_tasks": "projects",
    "0059_add_dev_task_interview_assistant": "dev_tasks",
    "0062_add_terminal_agent_settings": "terminal",
    "0067_add_docs_app_slice": "docs",
    "0069_add_conversa_slugs": "whatsapp",
    "0070_add_webmail_slugs": "webmail",
    "0071_add_dev_task_agent_conversation": "dev_tasks",
    "0073_add_webmail_smtp_from_email": "webmail",
    "0074_add_conversa_group_sender_stamp": "whatsapp",
    "0078_add_tickets_categories": "tickets",
    "0080_add_toolbox_mail_importer": "toolbox",
    "0094_add_carroz_slice": "carroz",
    "0096_add_carroz_external_sources": "carroz",
    "0118_create_rdo_slice_tables": "rdo",
    "0121_dev_solicitations_and_execution_mode": "dev_tasks",
    "0122_add_design_studio_blueprints_and_blocks": "design_studio",
    "0123_dev_tasks_domain_target_no_default": "dev_tasks",
}

# Skills exclusivas da instância-mãe sf.redepronta.com (removidas ao gerar fork derivado)
HOST_ONLY_SKILLS: tuple[str, ...] = (
    "sf-observa",
)

_ALEMBIC_META_NAMES: frozenset[str] = frozenset(
    {"revision", "down_revision", "branch_labels", "depends_on"}
)


def get_root_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def resolve_slice_dependencies(keep_optional: set[str]) -> set[str]:
    """Expande automaticamente dependências obrigatórias entre fatias opcionais."""
    resolved = {OPTIONAL_SLICE_ALIASES.get(s, s) for s in keep_optional}
    changed = True
    while changed:
        changed = False
        for s in list(resolved):
            for dep in SLICE_DEPENDENCIES.get(s, ()):
                if dep not in resolved:
                    print(f"[i] Incluindo automaticamente '{dep}' (dependência de '{s}')")
                    resolved.add(dep)
                    changed = True
    return resolved


def list_slices(root_dir: Path) -> None:
    slices_dir = root_dir / "apps" / "api" / "src" / "slices"
    web_dir = root_dir / "apps" / "web" / "src" / "features"

    print("=" * 70)
    print("SoftForge — Catálogo de Fatias (Core Fundacional vs. Add-ons)")
    print("=" * 70)
    print("\n[NÚCLEO FUNDACIONAL — Sempre Mantido (12 fatias)]:")
    for s in CORE_SLICES:
        api_ok = (slices_dir / s).exists()
        print(f"  - {s:<18} [{'PRESENTE' if api_ok else 'AUSENTE'}]")

    print("\n[FATIAS / APPS OPCIONAIS — Selecionáveis no Bootstrap]:")
    for s in OPTIONAL_SLICES:
        api_ok = (slices_dir / s).exists()
        web_dirs = SLICE_WEB_FEATURES.get(s, (s,))
        web_ok = any((web_dir / w).exists() for w in web_dirs)
        status = "ATIVA (API + Web)" if (api_ok and web_ok) else ("PARCIAL" if api_ok else "REMOVIDA")
        print(f"  - {s:<18} [{status}]")
    print("=" * 70)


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


def _strip_optional_fks_from_0025(source: str) -> str:
    """Remove FKs físicas para tabelas opcionais (`financas_parties`, `conversa_contacts`) em `0025`."""
    source = re.sub(
        r'\s*sa\.ForeignKey\("financas_parties\.id",\s*ondelete="SET NULL"\),',
        "",
        source,
    )
    source = re.sub(
        r'\s*sa\.ForeignKey\("conversa_contacts\.id",\s*ondelete="SET NULL"\),',
        "",
        source,
    )
    return source


def _extract_module_helpers_and_body(py_source: str, func_name: str) -> tuple[list[str], list[str]]:
    """Extrai constantes/helpers de módulo e as linhas internas de `upgrade`/`downgrade`."""
    tree = ast.parse(py_source)
    lines = py_source.splitlines()
    helper_lines: list[str] = []
    body_lines: list[str] = []

    for idx, node in enumerate(tree.body):
        # Ignora docstring de módulo e imports
        if idx == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target_node = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target_node, ast.Name) and target_node.id in _ALEMBIC_META_NAMES:
                continue
            start_l = node.lineno - 1
            end_l = node.end_lineno or len(lines)
            helper_lines.extend(lines[start_l:end_l])
            continue
        if isinstance(node, ast.FunctionDef):
            if node.name == func_name:
                if node.body:
                    start_l = node.body[0].lineno - 1
                    end_l = node.body[-1].end_lineno or len(lines)
                    body_lines = lines[start_l:end_l]
            elif node.name not in ("upgrade", "downgrade"):
                start_l = node.lineno - 1
                end_l = node.end_lineno or len(lines)
                helper_lines.extend(lines[start_l:end_l])

    return helper_lines, body_lines


def consolidate_baseline_migration(root_dir: Path, kept_optional: set[str]) -> Path:
    """Consolida as migrações mantidas em uma única `0001_initial_baseline.py` isolada por step."""
    versions_dir = root_dir / "apps" / "api" / "alembic" / "versions"
    migration_files = sorted(versions_dir.glob("*.py"), key=lambda p: p.name)

    step_functions: list[str] = []
    up_calls: list[str] = []
    down_calls: list[str] = []

    for mig_file in migration_files:
        stem = mig_file.stem
        owner_slice = MIGRATION_SLICE_MAP.get(stem)
        if owner_slice and owner_slice not in kept_optional:
            mig_file.unlink()
            continue

        # Em baseline nova consolidada, 0025 já nasce sem as FKs opcionais, tornando 0039 redundante
        if stem == "0039_decouple_pessoas_optional_slice_fks":
            mig_file.unlink()
            continue

        content = mig_file.read_text(encoding="utf-8")
        if stem == "0001_initial_baseline" and "projects" not in kept_optional:
            content = _strip_projects_from_0001(content)
        if stem == "0025_add_pessoas_app_slices":
            content = _strip_optional_fks_from_0025(content)

        helpers, up_lines = _extract_module_helpers_and_body(content, "upgrade")
        _, down_lines = _extract_module_helpers_and_body(content, "downgrade")

        safe_id = re.sub(r"[^0-9a-zA-Z_]", "_", stem)
        indented_helpers = ["    " + ln if ln.strip() else "" for ln in helpers]

        if up_lines:
            up_fn = f"_up_{safe_id}"
            fn_body = ("\n".join(indented_helpers) + "\n" if indented_helpers else "") + "\n".join(
                up_lines
            )
            step_functions.append(f"def {up_fn}() -> None:\n{fn_body}\n")
            up_calls.append(f"    {up_fn}()")

        if down_lines:
            down_fn = f"_down_{safe_id}"
            fn_body = ("\n".join(indented_helpers) + "\n" if indented_helpers else "") + "\n".join(
                down_lines
            )
            step_functions.append(f"def {down_fn}() -> None:\n{fn_body}\n")
            down_calls.insert(0, f"    {down_fn}()")

        if stem != "0001_initial_baseline":
            mig_file.unlink()

    vector_import = (
        "from pgvector.sqlalchemy import Vector  # noqa: F401\n"
        if "knowledge" in kept_optional
        else ""
    )
    steps_block = "\n\n".join(step_functions)
    consolidated_upgrade = "\n".join(up_calls) if up_calls else "    pass"
    consolidated_downgrade = "\n".join(down_calls) if down_calls else "    pass"

    baseline_path = versions_dir / "0001_initial_baseline.py"
    baseline_code = f'''"""Initial consolidated baseline migration for SoftForge derivative project.

Revision ID: 0001_initial_baseline
Revises:
Create Date: 2026-11-13 00:00:00.000000
Kept Optional Slices: {", ".join(sorted(kept_optional)) or "none (core only)"}
"""
from __future__ import annotations

import os  # noqa: F401
import re  # noqa: F401
import shutil  # noqa: F401
import uuid  # noqa: F401
from collections.abc import Sequence
from datetime import UTC, datetime  # noqa: F401
from pathlib import Path  # noqa: F401

import sqlalchemy as sa  # noqa: F401
from alembic import context, op  # noqa: F401
{vector_import}
revision: str = "0001_initial_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = ("softforge",)
depends_on: str | Sequence[str] | None = None


{steps_block}

def upgrade() -> None:
{consolidated_upgrade}


def downgrade() -> None:
{consolidated_downgrade}
'''
    baseline_path.write_text(baseline_code, encoding="utf-8")
    return baseline_path


def _prune_compose_2space_blocks(compose_path: Path, target_keys: set[str]) -> bool:
    """Remove blocos de 2 espaços (ex.: `  whatsapp-gateway:` e `  whatsapp_data:`) de arquivos docker-compose."""
    if not compose_path.is_file():
        return False
    lines = compose_path.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    skipping = False
    modified = False

    for line in lines:
        stripped = line.rstrip("\r\n")
        if stripped and not stripped.startswith("#"):
            indent = len(stripped) - len(stripped.lstrip(" "))
            if indent == 2 and stripped.lstrip(" ").split(":", 1)[0] in target_keys:
                skipping = True
                modified = True
                continue
            if skipping and indent <= 2:
                skipping = False
        if not skipping:
            out.append(line)

    if modified:
        compose_path.write_text("".join(out), encoding="utf-8")
    return modified


def prune_slices(
    root_dir: Path,
    keep_optional: set[str],
    consolidate_migrations: bool = True,
    dry_run: bool = False,
) -> list[str]:
    keep_resolved = resolve_slice_dependencies(keep_optional)
    to_remove = [s for s in OPTIONAL_SLICES if s not in keep_resolved]
    slices_dir = root_dir / "apps" / "api" / "src" / "slices"
    web_features_dir = root_dir / "apps" / "web" / "src" / "features"
    skills_dir = root_dir / ".agents" / "skills"

    print("=" * 70)
    print(f"SoftForge — Poda Modular de Fatias (dry_run={dry_run})")
    print(f"  Mantendo opcionais : {sorted(keep_resolved) or ['(nenhuma — apenas Core)']}")
    print(f"  Removendo opcionais: {to_remove or ['(nenhuma)']}")
    print("=" * 70)

    removed: list[str] = []
    for slice_name in to_remove:
        api_target = slices_dir / slice_name
        if api_target.exists():
            print(f"[-] Removendo fatia backend : {api_target.relative_to(root_dir)}")
            if not dry_run:
                shutil.rmtree(api_target)
            removed.append(slice_name)

        for feat_folder in SLICE_WEB_FEATURES.get(slice_name, (slice_name,)):
            if feat_folder in CORE_FRONTEND_FEATURES:
                continue
            web_target = web_features_dir / feat_folder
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
            for wa_script_name in (
                "backfill_whatsapp_media_to_storage.py",
                "import_whatsapp_archive_history.py",
            ):
                wa_script_path = root_dir / "tools" / "scripts" / wa_script_name
                if wa_script_path.exists():
                    print(f"[-] Removendo script CLI    : {wa_script_path.relative_to(root_dir)}")
                    if not dry_run:
                        wa_script_path.unlink()
            for compose_name in (
                "docker-compose.yml",
                "docker/compose.dev.yml",
                "docker/compose.prod.yml",
                "docker-compose.agy1.yml",
            ):
                c_file = root_dir / compose_name
                if c_file.is_file():
                    print(f"[-] Podando whatsapp-gateway : {compose_name}")
                    if not dry_run:
                        _prune_compose_2space_blocks(c_file, {"whatsapp-gateway", "whatsapp_data"})

        if slice_name == "dev_tasks":
            dev_tasks_script = root_dir / "tools" / "scripts" / "dev_tasks.py"
            if dev_tasks_script.exists():
                print(f"[-] Removendo script CLI    : {dev_tasks_script.relative_to(root_dir)}")
                if not dry_run:
                    dev_tasks_script.unlink()
            dev_tasks_skill = skills_dir / "sf-dev-tasks"
            if dev_tasks_skill.exists():
                print(f"[-] Removendo skill local   : {dev_tasks_skill.relative_to(root_dir)}")
                if not dry_run:
                    shutil.rmtree(dev_tasks_skill)

    # Em qualquer fork derivado, remove skills exclusivas da instância-mãe sf.redepronta.com
    for host_skill_name in HOST_ONLY_SKILLS:
        host_skill_path = skills_dir / host_skill_name
        if host_skill_path.exists():
            print(f"[-] Removendo skill host    : {host_skill_path.relative_to(root_dir)}")
            if not dry_run:
                shutil.rmtree(host_skill_path)

    if consolidate_migrations and not dry_run:
        baseline_path = consolidate_baseline_migration(root_dir, keep_resolved)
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
        help="Lista separada por vírgula de fatias opcionais a manter (ex: whatsapp,knowledge,suprimentos)",
    )
    parser.add_argument(
        "--keep-apps",
        type=str,
        default=None,
        help="Lista separada por vírgula de Apps opcionais a manter (ex: core,agentico,conversa,suprimentos)",
    )
    parser.add_argument(
        "--minimal",
        action="store_true",
        help="Remove todas as fatias opcionais, mantendo apenas as 12 fatias Core",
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
        raw_items = [
            OPTIONAL_SLICE_ALIASES.get(item.strip().lower(), item.strip().lower())
            for item in args.keep.split(",")
            if item.strip()
        ]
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
