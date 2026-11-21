#!/usr/bin/env python3
"""
sync_docs_portal.py
Sincroniza automaticamente todos os capítulos Markdown de `docs/pt-br/*.md` e `docs/en/*.md`
para o catálogo tipado `apps/web/src/features/docs/docsData.ts` consumido pelo portal `/docs/*`
(`DocsViewer.tsx`). Executado automaticamente pelo pipeline `tools/scripts/verify.py`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DOCS_PT_DIR = ROOT_DIR / "docs" / "pt-br"
DOCS_EN_DIR = ROOT_DIR / "docs" / "en"
OUTPUT_TS = ROOT_DIR / "apps" / "web" / "src" / "features" / "docs" / "docsData.ts"

# Mapeamento determinístico de capítulos (arquivo PT-BR, arquivo EN, slug na URL /docs/<slug>, categoria PT, categoria EN)
CHAPTER_CATALOG: list[tuple[str, str, str, str, str]] = [
    # 1. Primeiros Passos
    (
        "01-inicio-rapido.md",
        "01-getting-started.md",
        "inicio-rapido",
        "Primeiros Passos",
        "Getting Started",
    ),
    (
        "06-stack-tecnologica.md",
        "06-tech-stack.md",
        "stack-tecnologica",
        "Primeiros Passos",
        "Getting Started",
    ),
    (
        "05-faq-e-troubleshooting.md",
        "05-faq-and-troubleshooting.md",
        "faq-troubleshooting",
        "Primeiros Passos",
        "Getting Started",
    ),
    # 2. Arquitetura & Engenharia
    (
        "02-manual-do-framework.md",
        "02-framework-manual.md",
        "manual-do-framework",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "04-contratos-e-openapi.md",
        "04-contracts-and-openapi.md",
        "contratos-openapi",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "29-design-system-tabler-e-auditoria-rust.md",
        "29-tabler-design-system-and-rust-audit.md",
        "design-system-tabler",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "19-sistema-de-temas-e-multi-frontends.md",
        "19-theme-system-and-multi-frontends.md",
        "sistema-de-temas",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "20-interface-dashboard-frontend.md",
        "20-frontend-dashboard-interface.md",
        "interface-dashboard",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "21-politica-de-versionamento-e-releases.md",
        "21-versioning-and-release-policy.md",
        "versionamento-e-releases",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "26-template-upstream-e-produto.md",
        "26-upstream-template-and-product.md",
        "template-upstream-e-produto",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    (
        "25-deploy-em-producao.md",
        "25-production-deployment.md",
        "deploy-em-producao",
        "Arquitetura & Engenharia",
        "Architecture & Engineering",
    ),
    # 3. IA, MCP & Terminal PTY
    (
        "03-fluxo-de-desenvolvimento-com-ia.md",
        "03-ai-development-workflow.md",
        "desenvolvimento-com-ia",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "27-servidor-mcp-nativo.md",
        "27-native-mcp-server.md",
        "servidor-mcp-nativo",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "28-fatia-terminal-pty-hermes-agy.md",
        "28-terminal-pty-slice-hermes-agy.md",
        "terminal-pty-hermes-agy",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "22-fatia-dev-tasks-e-mcp-para-ia.md",
        "22-dev-tasks-slice-and-ai-mcp.md",
        "dev-tasks-e-mcp",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "25-fatia-knowledge-e-pgvector.md",
        "25-knowledge-and-pgvector-slice.md",
        "knowledge-e-pgvector",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "23-engenharia-reversa-e-migracao.md",
        "23-reverse-engineering-and-migration.md",
        "engenharia-reversa-e-migracao",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    (
        "32-arquitetura-ia-provedores-agentico-transcricao.md",
        "32-ai-architecture-providers-agentico-transcription.md",
        "arquitetura-ia-provedores-agentico",
        "IA, MCP & Terminal PTY",
        "AI, MCP & PTY Terminal",
    ),
    # 4. Fatias Core & Plataforma
    (
        "15-fatia-storage-e-arquivos.md",
        "15-storage-and-file-management.md",
        "storage-e-arquivos",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "08-autenticacao-social-oauth2.md",
        "08-social-auth-oauth2.md",
        "autenticacao-oauth2",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "14-fatia-convites-e-membros-rbac.md",
        "14-team-invites-and-rbac.md",
        "convites-e-membros-rbac",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "13-fatia-api-keys-pat.md",
        "13-api-keys-pat.md",
        "api-keys-pat",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "10-fatia-auditoria-compliance.md",
        "10-audit-and-compliance.md",
        "auditoria-e-compliance",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "11-fatia-notificacoes-inapp-websocket.md",
        "11-inapp-notifications-websocket.md",
        "notificacoes-websocket",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "12-fatia-webhooks-outbound.md",
        "12-outbound-webhooks.md",
        "webhooks-outbound",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "07-fatia-billing-mercado-pago.md",
        "07-billing-and-payments.md",
        "billing-mercado-pago",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "09-background-workers-arq.md",
        "09-background-workers-arq.md",
        "background-workers-arq",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "16-rate-limiting-e-protecao-contra-abuso.md",
        "16-rate-limiting-and-abuse-protection.md",
        "rate-limiting",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "17-fatia-feature-flags-e-toggles.md",
        "17-feature-flags-and-tenant-toggles.md",
        "feature-flags",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    (
        "18-internacionalizacao-i18n.md",
        "18-internationalization-i18n.md",
        "internacionalizacao-i18n",
        "Fatias Core & Plataforma",
        "Core & Platform Slices",
    ),
    # 5. Apps & Módulos de Negócio
    (
        "30-apps-e-modulos-de-negocio.md",
        "30-business-apps-and-modules.md",
        "apps-e-modulos-de-negocio",
        "Apps & Módulos de Negócio",
        "Business Apps & Modules",
    ),
    (
        "24-fatia-whatsapp-whatsmeow.md",
        "24-whatsapp-whatsmeow-slice.md",
        "whatsapp-whatsmeow",
        "Apps & Módulos de Negócio",
        "Business Apps & Modules",
    ),
    (
        "31-app-email-webmail-stalwart-jmap.md",
        "31-email-app-stalwart-jmap-webmail.md",
        "app-email-webmail-stalwart-jmap",
        "Apps & Módulos de Negócio",
        "Business Apps & Modules",
    ),
]


def _clean_inline_md(text: str) -> str:
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text.strip()


def _parse_markdown_file(md_path: Path, slug: str, category: str) -> dict[str, str]:
    raw = md_path.read_text(encoding="utf-8").strip()
    lines = raw.splitlines()

    title = slug.replace("-", " ").title()
    body_start_idx = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("# "):
            raw_title = stripped[2:].strip()
            # Remove prefixo numérico "22. " se houver para manter títulos limpos na sidebar
            raw_title = re.sub(r"^\d+\.\s*", "", raw_title)
            title = _clean_inline_md(raw_title)
            body_start_idx = idx + 1
            break

    # Extrai resumo a partir do primeiro blockquote (> ...) ou primeiro parágrafo
    summary_parts: list[str] = []
    content_start_idx = body_start_idx
    in_quote = False
    for idx in range(body_start_idx, min(len(lines), body_start_idx + 14)):
        stripped = lines[idx].strip()
        if not stripped:
            if in_quote:
                content_start_idx = idx + 1
                break
            continue
        if stripped.startswith(">"):
            in_quote = True
            q_line = stripped.lstrip(">").strip()
            if q_line:
                summary_parts.append(_clean_inline_md(q_line))
            content_start_idx = idx + 1
        elif in_quote:
            break
        elif stripped == "---":
            content_start_idx = idx + 1
            break
        else:
            break

    if not summary_parts:
        for idx in range(body_start_idx, min(len(lines), body_start_idx + 20)):
            stripped = lines[idx].strip()
            if stripped and not stripped.startswith("#") and stripped != "---":
                summary_parts.append(_clean_inline_md(stripped))
                break

    # Remove divisor "---" inicial se logo após o blockquote
    while content_start_idx < len(lines) and lines[content_start_idx].strip() in ("", "---"):
        content_start_idx += 1

    summary = " • ".join(summary_parts)[:220] if summary_parts else title
    body = "\n".join(lines[content_start_idx:]).strip()
    rel_source = str(md_path.relative_to(ROOT_DIR)).replace("\\", "/")

    return {
        "id": slug,
        "title": title,
        "category": category,
        "summary": summary,
        "sourcePath": rel_source,
        "content": body,
    }


def build_locale_data(lang: str) -> dict:
    is_pt = lang == "pt-br"
    cat_map: dict[str, list[dict[str, str]]] = {}
    cat_order: list[str] = []

    for pt_file, en_file, slug, cat_pt, cat_en in CHAPTER_CATALOG:
        md_dir = DOCS_PT_DIR if is_pt else DOCS_EN_DIR
        fname = pt_file if is_pt else en_file
        md_path = md_dir / fname
        if not md_path.exists():
            # Fallback para PT-BR caso arquivo EN não exista
            md_path = DOCS_PT_DIR / pt_file
        if not md_path.exists():
            continue

        category = cat_pt if is_pt else cat_en
        if category not in cat_map:
            cat_map[category] = []
            cat_order.append(category)

        article = _parse_markdown_file(md_path, slug=slug, category=category)
        cat_map[category].append(article)

    # Inclui quaisquer novos arquivos .md em docs/pt-br/ que ainda não estejam em CHAPTER_CATALOG
    known_pt_files = {item[0] for item in CHAPTER_CATALOG}
    extra_cat = "Outros Capítulos" if is_pt else "Additional Chapters"
    for extra_md in sorted(DOCS_PT_DIR.glob("*.md")):
        if extra_md.name in known_pt_files:
            continue
        slug = re.sub(r"^\d+-", "", extra_md.stem)
        if extra_cat not in cat_map:
            cat_map[extra_cat] = []
            cat_order.append(extra_cat)
        cat_map[extra_cat].append(_parse_markdown_file(extra_md, slug=slug, category=extra_cat))

    return {
        "label": "Português" if is_pt else "English",
        "navTitle": "Documentação SoftForge" if is_pt else "SoftForge Documentation",
        "backToApp": "Voltar para o App" if is_pt else "Back to App",
        "searchPlaceholder": "Buscar capítulos, fatias ou comandos..." if is_pt else "Search chapters, slices, or commands...",
        "categories": [{"name": c, "articles": cat_map[c]} for c in cat_order],
    }


def main() -> None:
    data = {
        "pt-br": build_locale_data("pt-br"),
        "en": build_locale_data("en"),
    }

    ts_header = """// ARQUIVO GERADO AUTOMATICAMENTE POR `python3 tools/scripts/sync_docs_portal.py`
// NÃO EDITE ESTE ARQUIVO MANUALMENTE — EDITE OS CAPÍTULOS EM `docs/pt-br/*.md` E `docs/en/*.md`.

export interface DocArticle {
  id: string;
  title: string;
  category: string;
  summary: string;
  sourcePath: string;
  content: string;
}

export interface DocsLocale {
  label: string;
  navTitle: string;
  backToApp: string;
  searchPlaceholder: string;
  categories: {
    name: string;
    articles: DocArticle[];
  }[];
}

export const DOCS_DATA: Record<"pt-br" | "en", DocsLocale> = """

    json_payload = json.dumps(data, ensure_ascii=False, indent=2)
    OUTPUT_TS.write_text(f"{ts_header}{json_payload};\n", encoding="utf-8")
    pt_count = sum(len(c["articles"]) for c in data["pt-br"]["categories"])
    en_count = sum(len(c["articles"]) for c in data["en"]["categories"])
    print(f"[OK] Portal /docs sincronizado: {pt_count} capítulos (PT-BR) e {en_count} capítulos (EN) -> {OUTPUT_TS.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
