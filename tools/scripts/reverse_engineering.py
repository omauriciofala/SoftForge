"""SoftForge — Assistente de Engenharia Reversa, Migração com ETL e Quarentena de Legados.

Utilitário para inicializar áreas de análise segura em `staging/`, gerar template de ETL
idempotente (`etl_migrate.py`), sincronizar especificações e glossário com o Segundo Cérebro
no Obsidian (`5. Agêntico/Projetos/<dominio>/`) e auditar fatias migradas.
"""

import argparse
from datetime import date
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Lista de bibliotecas/frameworks estritamente proibidos de serem importados
PROHIBITED_BACKEND_IMPORTS = [
    "django",
    "flask",
    "express",
    "prisma",
    "typeorm",
    "peewee",
    "tortoise",
    "pymongo",
    "bottle",
    "falcon",
    "fastify",
]

PROHIBITED_FRONTEND_IMPORTS = [
    "bootstrap",
    "antd",
    "@mui",
    "material-ui",
    "@chakra-ui",
    "jquery",
    "semantic-ui",
    "bulma",
    "foundation-sites",
]

# Opcional: pasta de projetos no Obsidian que recebe o plano e o glossário da migração.
OBSIDIAN_PROJECTS_DIR = os.environ.get("SOFTFORGE_OBSIDIAN_PROJECTS_DIR", "").strip()

ETL_TEMPLATE = '''"""Script de ETL Idempotente para Migração de Dados Legados -> SoftForge ({SYSTEM_NAME}).

Características:
- Conversão determinística de IDs inteiros legados para UUIDv5 (`legacy_to_uuid`),
  preservando relacionamentos (FKs) em múltiplas execuções sem duplicar registros.
- Suporte a `--dry-run` (valida leitura, transformação e contagem sem gravar no destino).
- Mapeamento opcional de anexos/mídias em `/var/repo/` para a fatia `storage` (`stored_files`).
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import uuid

# Namespace fixo do projeto para geração determinística de UUIDv5
MIGRATION_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_DNS, "softforge.migration.{SYSTEM_NAME}")


def legacy_to_uuid(entity_type: str, legacy_id: int | str) -> uuid.UUID:
    """Converte um ID legado (ex: INT auto_increment) em um UUIDv5 determinístico."""
    key = f"{{entity_type.strip().lower()}}:{{str(legacy_id).strip()}}"
    return uuid.uuid5(MIGRATION_NAMESPACE, key)


async def run_etl(
    workspace_id: uuid.UUID,
    source_dsn: str | None,
    repo_dir: Path | None,
    dry_run: bool = True,
) -> dict[str, int]:
    print("=" * 65)
    print(f"[ETL {SYSTEM_NAME}] Iniciando migração (dry_run={{dry_run}})")
    print(f"  Workspace alvo : {{workspace_id}}")
    print(f"  Fonte legada   : {{source_dsn or '(configurar DSN ou dump)'}}")
    print(f"  Acervo /var/repo: {{repo_dir or '(nenhum)'}}")
    print("=" * 65)

    stats = {{"read": 0, "migrated": 0, "attachments_linked": 0, "skipped": 0}}

    # TODO: 1. Ler registros da fonte legada (MariaDB/MySQL/SQLite/JSON)
    # Exemplo de conversão determinística de chaves:
    # item_uuid = legacy_to_uuid("{TARGET_SLICE}", row["id"])

    # TODO: 2. Fazer upsert idempotente na sessão AsyncSession do SoftForge
    # Se `dry_run=True`, apenas validar os schemas Pydantic / modelos e fazer rollback ao final.

    print(f"[ETL {SYSTEM_NAME}] Resumo: {{stats}}")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ETL Idempotente do sistema legado '{SYSTEM_NAME}' para o SoftForge"
    )
    parser.add_argument(
        "--workspace-id",
        required=True,
        help="UUID do Workspace de destino no SoftForge",
    )
    parser.add_argument(
        "--source-dsn",
        default=os.environ.get("LEGACY_SOURCE_DSN"),
        help="DSN de leitura do banco legado (ou caminho de arquivo SQLite/JSON)",
    )
    parser.add_argument(
        "--repo-dir",
        default="/var/repo/{SYSTEM_NAME}",
        help="Diretório de mídias/anexos em /var/repo/",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Executa validação completa sem commitar alterações no banco de destino",
    )
    args = parser.parse_args()

    ws_uuid = uuid.UUID(args.workspace_id)
    repo_path = Path(args.repo_dir) if args.repo_dir else None
    asyncio.run(run_etl(ws_uuid, args.source_dsn, repo_path, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
'''


def get_root_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def to_pascal_case(snake_str: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[_-]", snake_str) if part)


def sync_obsidian_artifacts(
    system_name: str, target_slice: str, spec_content: str, domain: str | None
) -> None:
    """Sincroniza o plano de extração e inicializa o Glossario.md no Obsidian se disponível."""
    if not OBSIDIAN_PROJECTS_DIR or not domain:
        return

    target_domain = domain
    project_vault_dir = Path(OBSIDIAN_PROJECTS_DIR) / target_domain
    if not project_vault_dir.exists():
        return

    plans_dir = project_vault_dir / "Planos"
    plans_dir.mkdir(parents=True, exist_ok=True)
    today_str = date.today().isoformat()
    plan_file = plans_dir / f"{today_str} - Extracao e Migracao ({system_name}).md"
    if not plan_file.exists():
        plan_file.write_text(spec_content, encoding="utf-8")
        print(f"🧠 Plano de extração sincronizado no Obsidian: {plan_file}")

    glossary_file = project_vault_dir / "Glossario.md"
    if not glossary_file.exists():
        glossary_file.write_text(
            f"# 📖 Glossário de Domínio — `{target_domain}`\n\n"
            f"Termos de negócio extraídos na migração de `{system_name}` (`{target_slice}`).\n",
            encoding="utf-8",
        )
        print(f"📖 Glossario.md inicializado no Obsidian: {glossary_file}")


def init_staging_workspace(name: str, domain: str | None = None) -> None:
    system_name = re.sub(r"[^a-zA-Z0-9_-]", "", name.strip().lower())
    if not system_name:
        print("[ERRO] Nome do sistema inválido. Use caracteres alfanuméricos.")
        sys.exit(1)

    root_dir = get_root_dir()
    staging_dir = root_dir / "staging"
    project_dir = staging_dir / system_name
    source_dir = project_dir / "source"
    template_path = staging_dir / "TEMPLATE_EXTRACTION.md"

    if project_dir.exists():
        print(f"⚠️ A pasta de quarentena '{system_name}' já existe em: {project_dir}")
        return

    os.makedirs(source_dir, exist_ok=True)

    # Criação de .gitignore local de proteção em profundidade
    local_gitignore = project_dir / ".gitignore"
    local_gitignore.write_text(
        "# Isolamento estrito de quarentena\n*\n!.gitignore\n!EXTRACTION_SPEC.md\n!etl_migrate.py\n",
        encoding="utf-8",
    )

    target_slice = system_name.replace("-", "_")
    target_pascal = to_pascal_case(target_slice)

    # Geração de EXTRACTION_SPEC.md a partir do template
    spec_path = project_dir / "EXTRACTION_SPEC.md"
    if template_path.exists():
        template_content = template_path.read_text(encoding="utf-8")
        spec_content = (
            template_content.replace("{SYSTEM_NAME}", system_name)
            .replace("{TARGET_SLICE}", target_slice)
            .replace("{TARGET_SLICE_PASCAL}", target_pascal)
        )
    else:
        spec_content = f"# Especificação de Extração: {system_name}\n\nDocumente aqui as regras mapeadas.\n"

    spec_path.write_text(spec_content, encoding="utf-8")

    # Geração do script template de ETL idempotente
    etl_path = project_dir / "etl_migrate.py"
    etl_content = ETL_TEMPLATE.replace("{SYSTEM_NAME}", system_name).replace(
        "{TARGET_SLICE}", target_slice
    )
    etl_path.write_text(etl_content, encoding="utf-8")

    # Sincronização opcional com a pasta canônica do projeto no Obsidian
    sync_obsidian_artifacts(system_name, target_slice, spec_content, domain)

    print(f"✨ Área de quarentena criada com sucesso para: '{system_name}'")
    print(f"📁 Caminho da quarentena: {project_dir}")
    print(f"📄 Especificação gerada : {spec_path}")
    print(f"🔄 Template ETL gerado  : {etl_path}")
    print("\n👉 Próximos passos:")
    print(f"   1. Copie o repositório/arquivos legados para: {source_dir}")
    print(f"   2. Preencha o documento de especificação e Glossário em: {spec_path}")
    print(f"   3. Execute o scaffold da fatia: python tools/scripts/slice_scaffold.py --name {target_slice}")
    print(f"   4. Homologue o ETL em dry-run: python {etl_path.relative_to(root_dir)} --workspace-id <UUID> --dry-run")
    print(f"   5. Audite a fatia com: python tools/scripts/reverse_engineering.py audit --slice {target_slice}")


def list_staging_workspaces() -> None:
    root_dir = get_root_dir()
    staging_dir = root_dir / "staging"

    if not staging_dir.exists():
        print("Nenhuma pasta de staging encontrada.")
        return

    print("=" * 60)
    print("SoftForge — Projetos em Quarentena para Engenharia Reversa")
    print("=" * 60)

    count = 0
    for item in sorted(staging_dir.iterdir(), key=lambda p: p.name):
        if item.is_dir() and not item.name.startswith("."):
            count += 1
            has_spec = (item / "EXTRACTION_SPEC.md").exists()
            has_etl = (item / "etl_migrate.py").exists()
            has_source = (item / "source").exists() and any((item / "source").iterdir())
            spec_badge = "[SPEC OK]" if has_spec else "[SEM SPEC]"
            etl_badge = "[ETL OK]" if has_etl else "[SEM ETL]"
            source_badge = "[SOURCE CARREGADO]" if has_source else "[SOURCE VAZIO]"
            print(f"- {item.name:<22} {spec_badge:<11} {etl_badge:<10} {source_badge}")

    if count == 0:
        print("Nenhum projeto registrado no momento em staging/.")
    print("=" * 60)


def resolve_slice_dir(root_dir: Path, slice_name: str) -> Path | None:
    """Localiza a fatia tanto em `src/slices/` quanto em `src/app_slices/`."""
    candidates = [
        root_dir / "apps" / "api" / "src" / "slices" / slice_name,
        root_dir / "apps" / "api" / "src" / "app_slices" / slice_name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def audit_slice_compliance(slice_name: str) -> bool:
    slice_name = slice_name.strip().lower()
    root_dir = get_root_dir()
    api_slice_dir = resolve_slice_dir(root_dir, slice_name)
    web_feature_dir = root_dir / "apps" / "web" / "src" / "features" / slice_name

    print("=" * 60)
    print(f"SoftForge — Auditoria de Conformidade Arquitetural: '{slice_name}'")
    print("=" * 60)

    if api_slice_dir is None:
        print(
            f"[ERRO] A fatia de backend '{slice_name}' não existe em 'src/slices/' nem em 'src/app_slices/'."
        )
        return False

    errors: list[str] = []
    warnings: list[str] = []

    # 1. Checagem de arquivos estruturais obrigatórios no Backend
    required_files = [
        "__init__.py",
        "models.py",
        "schemas.py",
        "service.py",
        "router.py",
        f"tests/test_{slice_name}_slice.py",
    ]
    for rel_path in required_files:
        fpath = api_slice_dir / rel_path
        if not fpath.exists():
            errors.append(f"Arquivo obrigatório não encontrado no backend: {rel_path}")

    # 2. Análise de código em models.py (Base, workspace_id)
    models_file = api_slice_dir / "models.py"
    if models_file.exists():
        content = models_file.read_text(encoding="utf-8")
        if "from src.core.database import Base" not in content and "(Base)" not in content:
            errors.append("models.py não herda de 'src.core.database.Base'.")
        if slice_name != "auth" and "workspace_id" not in content:
            errors.append("models.py não possui campo 'workspace_id' para multi-tenancy.")

    # 3. Análise de imports proibidos no Backend
    for py_file in api_slice_dir.rglob("*.py"):
        try:
            content = py_file.read_text(encoding="utf-8")
            for prohibited in PROHIBITED_BACKEND_IMPORTS:
                if re.search(rf"\b(import|from)\s+{prohibited}\b", content):
                    errors.append(
                        f"Import proibido no backend ({prohibited}) detectado em: {py_file.name}"
                    )
        except Exception:
            pass

    # 4. Análise do Frontend (se houver implementação correspondente)
    if web_feature_dir.exists():
        print(f"[*] Verificando conformidade do frontend em: {web_feature_dir}")
        for ext in ["*.css", "*.scss", "*.less"]:
            for css_file in web_feature_dir.rglob(ext):
                warnings.append(
                    f"Folha de estilo legada encontrada em feature: {css_file.name}. Prefira classes Tailwind e componentes nativos."
                )

        for ts_file in web_feature_dir.rglob("*.tsx"):
            try:
                content = ts_file.read_text(encoding="utf-8")
                for prohibited in PROHIBITED_FRONTEND_IMPORTS:
                    if prohibited in content:
                        errors.append(
                            f"Dependência visual proibida ({prohibited}) encontrada em: {ts_file.name}. Use exclusivamente o design system SoftForge."
                        )
            except Exception:
                pass

    # Relatório Final
    if errors:
        print("\n❌ FALHAS DETECTADAS:")
        for err in errors:
            print(f"  - {err}")
    else:
        print("\n✅ ESTRUTURA E ISOLAMENTO 100% EM CONFORMIDADE COM O SOFTFORGE!")

    if warnings:
        print("\n⚠️ AVISOS DE ATENÇÃO:")
        for warn in warnings:
            print(f"  - {warn}")

    print("=" * 60)
    return len(errors) == 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SoftForge — Gerenciamento de Engenharia Reversa, ETL e Quarentena"
    )
    subparsers = parser.add_subparsers(dest="command", help="Comando a executar")

    # init
    init_parser = subparsers.add_parser(
        "init", help="Inicializa uma nova área de quarentena + template ETL em staging/"
    )
    init_parser.add_argument(
        "--name", required=True, help="Nome do sistema externo a analisar (ex: rdo-legado)"
    )
    init_parser.add_argument(
        "--domain",
        default=None,
        help="Domínio canônico no Obsidian (ex: rdo.exemplo.com) para sincronizar Plano e Glossário",
    )

    # list
    subparsers.add_parser("list", help="Lista todos os sistemas em quarentena em staging/")

    # audit
    audit_parser = subparsers.add_parser(
        "audit", help="Audita uma fatia vertical migrada contra regras e contaminação de código"
    )
    audit_parser.add_argument(
        "--slice", required=True, help="Nome da fatia a auditar (ex: projects, billing)"
    )

    args = parser.parse_args()

    if args.command == "init":
        init_staging_workspace(args.name, domain=args.domain)
    elif args.command == "list":
        list_staging_workspaces()
    elif args.command == "audit":
        success = audit_slice_compliance(args.slice)
        sys.exit(0 if success else 1)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
