#!/usr/bin/env python3
"""
sf-docs-release.py — Geração assistida da documentação do Manual do Desenvolvedor por release.

Passo pós-promoção do comando `/sf-atualiza-prod`. Agrega a atividade de TODAS as tarefas
promovidas em uma release (`dev_tasks` com `prod_version == vX.Y.Z`) + o `git diff` da faixa de tags,
mapeia `target_files`/`slice_name` -> capítulos candidatos do livro `manual-do-desenvolvedor` (App Docs,
100% PT-BR) e produz um *manifest* que habilita o subagente da skill `sf-docs-release` a atualizar
APENAS as páginas afetadas via MCP (`get_docs_page` / `upsert_docs_page`).

Subcomandos:
  prepare --version vX.Y.Z [--with-task] [--dry-run]   Gera o manifest em staging/docs-release/<v>/
  apply   --version vX.Y.Z [--dry-run] [--no-commit]   Encerra a tarefa pós-release de docs
  selftest                                             Verificação determinística (sem rede)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEV_TASKS_CLI = ROOT_DIR / "tools" / "scripts" / "dev_tasks.py"
SEED_MANUAL_PATH = ROOT_DIR / "tools" / "scripts" / "seed_data" / "developer_manual_pt_br.json"
STAGING_ROOT = ROOT_DIR / "staging" / "docs-release"
DOMAIN = "softforge.redepronta.com"
DEV_MANUAL_BOOK_SLUG = "manual-do-desenvolvedor"

# Catálogo canônico embutido dos 33 guias PT-BR do livro `manual-do-desenvolvedor` (VitePress aposentado)
MANUAL_DEV_CATALOG: list[dict[str, str]] = [
    {"slug": "inicio-rapido", "pt": "01-inicio-rapido.md", "cat_pt": "Primeiros Passos", "title": "Início Rápido"},
    {"slug": "stack-tecnologica", "pt": "06-stack-tecnologica.md", "cat_pt": "Primeiros Passos", "title": "Stack Tecnológica"},
    {"slug": "faq-troubleshooting", "pt": "05-faq-e-troubleshooting.md", "cat_pt": "Primeiros Passos", "title": "FAQ e Troubleshooting"},
    {"slug": "manual-do-framework", "pt": "02-manual-do-framework.md", "cat_pt": "Arquitetura & Engenharia", "title": "Manual do Framework"},
    {"slug": "contratos-openapi", "pt": "04-contratos-e-openapi.md", "cat_pt": "Arquitetura & Engenharia", "title": "Contratos e OpenAPI"},
    {"slug": "design-system-tabler", "pt": "29-design-system-tabler-e-auditoria-rust.md", "cat_pt": "Arquitetura & Engenharia", "title": "Design System Tabler & Auditoria Rust"},
    {"slug": "sistema-de-temas", "pt": "19-sistema-de-temas-e-multi-frontends.md", "cat_pt": "Arquitetura & Engenharia", "title": "Sistema de Temas & Multi-Frontends"},
    {"slug": "interface-dashboard", "pt": "20-interface-dashboard-frontend.md", "cat_pt": "Arquitetura & Engenharia", "title": "Interface Dashboard Frontend"},
    {"slug": "versionamento-e-releases", "pt": "21-politica-de-versionamento-e-releases.md", "cat_pt": "Arquitetura & Engenharia", "title": "Política de Versionamento e Releases"},
    {"slug": "template-upstream-e-produto", "pt": "26-template-upstream-e-produto.md", "cat_pt": "Arquitetura & Engenharia", "title": "Template Upstream & Produto"},
    {"slug": "deploy-em-producao", "pt": "25-deploy-em-producao.md", "cat_pt": "Arquitetura & Engenharia", "title": "Deploy em Produção"},
    {"slug": "desenvolvimento-com-ia", "pt": "03-fluxo-de-desenvolvimento-com-ia.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Fluxo de Desenvolvimento com IA"},
    {"slug": "servidor-mcp-nativo", "pt": "27-servidor-mcp-nativo.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Servidor MCP Nativo"},
    {"slug": "terminal-pty-hermes-agy", "pt": "28-fatia-terminal-pty-hermes-agy.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Fatia Terminal PTY (Hermes & Agy)"},
    {"slug": "dev-tasks-e-mcp", "pt": "22-fatia-dev-tasks-e-mcp-para-ia.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Fatia DevTasks & MCP para IA"},
    {"slug": "knowledge-e-pgvector", "pt": "25-fatia-knowledge-e-pgvector.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Fatia Knowledge & pgvector"},
    {"slug": "engenharia-reversa-e-migracao", "pt": "23-engenharia-reversa-e-migracao.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Engenharia Reversa & Migração"},
    {"slug": "arquitetura-ia-provedores-agentico", "pt": "32-arquitetura-ia-provedores-agentico-transcricao.md", "cat_pt": "IA, MCP & Terminal PTY", "title": "Arquitetura de IA, Provedores & Transcrição"},
    {"slug": "storage-e-arquivos", "pt": "15-fatia-storage-e-arquivos.md", "cat_pt": "Fatias Core & Plataforma", "title": "Fatia Storage & Arquivos"},
    {"slug": "autenticacao-oauth2", "pt": "08-autenticacao-social-oauth2.md", "cat_pt": "Fatias Core & Plataforma", "title": "Autenticação Social OAuth2"},
    {"slug": "convites-e-membros-rbac", "pt": "14-fatia-convites-e-membros-rbac.md", "cat_pt": "Fatias Core & Plataforma", "title": "Convites & Membros (RBAC)"},
    {"slug": "api-keys-pat", "pt": "13-fatia-api-keys-pat.md", "cat_pt": "Fatias Core & Plataforma", "title": "Fatia API Keys (PAT)"},
    {"slug": "auditoria-e-compliance", "pt": "10-fatia-auditoria-compliance.md", "cat_pt": "Fatias Core & Plataforma", "title": "Fatia Auditoria & Compliance"},
    {"slug": "notificacoes-websocket", "pt": "11-fatia-notificacoes-inapp-websocket.md", "cat_pt": "Fatias Core & Plataforma", "title": "Notificações In-App WebSocket"},
    {"slug": "webhooks-outbound", "pt": "12-fatia-webhooks-outbound.md", "cat_pt": "Fatias Core & Plataforma", "title": "Webhooks Outbound"},
    {"slug": "billing-mercado-pago", "pt": "07-fatia-billing-mercado-pago.md", "cat_pt": "Fatias Core & Plataforma", "title": "Fatia Billing Mercado Pago"},
    {"slug": "background-workers-arq", "pt": "09-background-workers-arq.md", "cat_pt": "Fatias Core & Plataforma", "title": "Background Workers ARQ"},
    {"slug": "rate-limiting", "pt": "16-rate-limiting-e-protecao-contra-abuso.md", "cat_pt": "Fatias Core & Plataforma", "title": "Rate Limiting & Proteção"},
    {"slug": "feature-flags", "pt": "17-fatia-feature-flags-e-toggles.md", "cat_pt": "Fatias Core & Plataforma", "title": "Feature Flags & Toggles"},
    {"slug": "internacionalizacao-i18n", "pt": "18-internacionalizacao-i18n.md", "cat_pt": "Fatias Core & Plataforma", "title": "Internacionalização (i18n)"},
    {"slug": "apps-e-modulos-de-negocio", "pt": "30-apps-e-modulos-de-negocio.md", "cat_pt": "Apps & Módulos de Negócio", "title": "Apps & Módulos de Negócio"},
    {"slug": "whatsapp-whatsmeow", "pt": "24-fatia-whatsapp-whatsmeow.md", "cat_pt": "Apps & Módulos de Negócio", "title": "Fatia WhatsApp (whatsmeow)"},
    {"slug": "app-email-webmail-stalwart-jmap", "pt": "31-app-email-webmail-stalwart-jmap.md", "cat_pt": "Apps & Módulos de Negócio", "title": "App E-mail Webmail (Stalwart/JMAP)"},
]


def load_chapter_catalog() -> list[dict]:
    if SEED_MANUAL_PATH.exists():
        try:
            seed = json.loads(SEED_MANUAL_PATH.read_text(encoding="utf-8"))
            pages = seed.get("pages") or []
            if pages:
                return [
                    {
                        "pt": pg.get("source_filename") or f"{pg['slug']}.md",
                        "slug": pg["slug"],
                        "cat_pt": pg.get("chapter_name") or "",
                        "title": pg.get("title") or pg["slug"],
                    }
                    for pg in pages
                ]
        except Exception:
            pass
    return [dict(item) for item in MANUAL_DEV_CATALOG]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def filter_release_tasks(tasks: list[dict], version: str) -> list[dict]:
    """Tarefas cujo prod_version casa com a versão da release."""
    target = (version or "").strip()
    return [t for t in tasks if (t.get("prod_version") or "").strip() == target]


def _slice_tokens(slice_name: str) -> set[str]:
    s = (slice_name or "").strip().lower()
    if not s:
        return set()
    return {tok for tok in {s, s.replace("_", "-"), s.replace("-", "_")} if tok}


def _add_candidate(acc: dict, chapter: dict, reason: str) -> None:
    slug = chapter["slug"]
    entry = acc.setdefault(
        slug,
        {
            "slug": slug,
            "pt": chapter.get("pt") or f"{slug}.md",
            "title": chapter.get("title") or slug,
            "book_slug": DEV_MANUAL_BOOK_SLUG,
            "reasons": [],
        },
    )
    if reason not in entry["reasons"]:
        entry["reasons"].append(reason)


def map_candidates(
    tasks: list[dict],
    catalog: list[dict],
    _docs_pt_dir: Path | None = None,
) -> list[dict]:
    """Mapeia tarefas -> páginas candidatas no livro `manual-do-desenvolvedor` (App Docs)."""
    acc: dict = {}
    for task in tasks:
        code = task.get("code") or ""
        slice_name = task.get("slice_name") or ""
        targets = task.get("target_files") or []

        for tf in targets:
            norm = str(tf).replace("\\", "/")
            fname = norm.rsplit("/", 1)[-1]
            for chapter in catalog:
                if chapter.get("pt") == fname or chapter["slug"] == _norm(fname.removesuffix(".md")):
                    _add_candidate(acc, chapter, f"{code}: arquivo-alvo direto ({norm})")

        tokens = _slice_tokens(slice_name)
        if tokens:
            for chapter in catalog:
                hay_name = _norm(f"{chapter.get('pt', '')} {chapter['slug']}")
                if any(_norm(tok) in hay_name for tok in tokens):
                    _add_candidate(acc, chapter, f"{code}: slice '{slice_name}' no capítulo")

    return sorted(acc.values(), key=lambda c: c["pt"])


def build_manifest(
    version: str,
    domain: str,
    tasks: list[dict],
    diff_stat: str,
    candidates: list[dict],
    generated_at: str,
) -> dict:
    return {
        "version": version,
        "domain": domain,
        "target_book_slug": DEV_MANUAL_BOOK_SLUG,
        "generated_at": generated_at,
        "task_count": len(tasks),
        "tasks": [
            {
                "code": t.get("code"),
                "title": t.get("title"),
                "task_type": t.get("task_type"),
                "slice_name": t.get("slice_name"),
                "dev_commit_sha": t.get("dev_commit_sha"),
                "delivery_summary": t.get("delivery_summary"),
            }
            for t in tasks
        ],
        "diff_stat": diff_stat,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


def _run(cmd: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT_DIR))
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def git_diff_stat(version: str) -> str:
    code, out, _ = _run(["git", "-C", str(ROOT_DIR), "tag", "-l", "v*", "--sort=-v:refname"])
    if code != 0:
        return ""
    tags = out.split()
    if version not in tags:
        return ""
    idx = tags.index(version)
    if idx + 1 >= len(tags):
        return ""
    prev = tags[idx + 1]
    code, out, _ = _run(["git", "-C", str(ROOT_DIR), "diff", "--stat", f"{prev}..{version}"])
    return out if code == 0 else ""


def fetch_release_tasks(version: str) -> list[dict]:
    """Lista tarefas concluídas e enriquece as da versão com target_files/delivery_summary."""
    code, out, err = _run(
        [sys.executable, str(DEV_TASKS_CLI), "list", "--json", "--status", "completed", "--limit", "500"]
    )
    if code != 0:
        print(f"[AVISO] Não foi possível listar tarefas ({err or 'erro'}); manifest seguirá sem tarefas.", file=sys.stderr)
        return []
    try:
        payload = json.loads(out)
    except json.JSONDecodeError:
        return []
    items = payload if isinstance(payload, list) else payload.get("items", payload.get("tasks", []))
    release = filter_release_tasks(items, version)

    enriched: list[dict] = []
    for task in release:
        tcode = task.get("code")
        if not tcode:
            enriched.append(task)
            continue
        rcode, rout, _ = _run([sys.executable, str(DEV_TASKS_CLI), "get", str(tcode), "--json"])
        if rcode == 0:
            try:
                enriched.append(json.loads(rout))
                continue
            except json.JSONDecodeError:
                pass
        enriched.append(task)
    return enriched


def provision_doc_task(version: str, manifest: dict) -> str | None:
    """Cria+planeja+assume uma tarefa doc/infra para o subagente (atualização via App Docs MCP)."""
    candidates = manifest.get("candidates", [])
    target_files = ["tools/scripts/seed_data/developer_manual_pt_br.json"]
    title = f"Docs pos-release {version}: revisar Manual do Desenvolvedor (App Docs)"
    instruction = (
        f"Atualizar as páginas afetadas do livro '{DEV_MANUAL_BOOK_SLUG}' no App Docs "
        f"(via ferramentas MCP `get_docs_page` e `upsert_docs_page`) para a release {version} "
        f"(ver staging/docs-release/{version}/manifest.json). Conteúdo 100% PT-BR."
    )
    code, out, err = _run([
        sys.executable, str(DEV_TASKS_CLI), "create",
        "--title", title, "--slice", "docs", "--task-type", "doc", "--priority", "medium",
        "--initial-status", "interview", "--instruction", instruction, "--json",
    ])
    if code != 0:
        print(f"[AVISO] Falha ao criar tarefa de docs: {err}", file=sys.stderr)
        return None
    try:
        task_code = json.loads(out).get("code")
    except json.JSONDecodeError:
        return None
    if not task_code:
        return None
    plan_md = (
        f"Atualizar páginas do livro `{DEV_MANUAL_BOOK_SLUG}` no App Docs (MCP `upsert_docs_page`) "
        f"para a release {version}. Candidatos: {', '.join(c['slug'] for c in candidates) or 'n/d'}."
    )
    _run([
        sys.executable, str(DEV_TASKS_CLI), "plan", str(task_code),
        "--plan-markdown", plan_md,
        "--target-files", ",".join(target_files),
        "--criteria", "Páginas afetadas atualizadas em PT-BR no livro manual-do-desenvolvedor via MCP",
        "--verify-cmd", "python3 scripts/sf-docs-release.py selftest",
        "--author", "sf-docs-release",
    ])
    _run([sys.executable, str(DEV_TASKS_CLI), "claim", str(task_code), "--agent", "sf-docs-release"])
    return str(task_code)


def cmd_prepare(args: argparse.Namespace) -> int:
    version = args.version.strip()
    if not version:
        print("[ERRO] --version é obrigatório.", file=sys.stderr)
        return 2

    catalog = load_chapter_catalog()
    tasks = fetch_release_tasks(version)
    diff_stat = git_diff_stat(version)
    candidates = map_candidates(tasks, catalog)
    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = build_manifest(version, DOMAIN, tasks, diff_stat, candidates, generated_at)

    out_dir = STAGING_ROOT / version
    print(f"[sf-docs-release] Release {version}: {len(tasks)} tarefa(s), {len(candidates)} capítulo(s) candidato(s).")
    for cand in candidates:
        print(f"  - {cand['slug']} ({cand['pt']}) <- {'; '.join(cand['reasons'])}")

    if args.dry_run:
        print(f"[DRY-RUN] Manifest NÃO escrito. Destino: {out_dir}")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    prompt_lines = [
        f"# Docs pós-release {version} — instruções do subagente (App Docs MCP)",
        "",
        f"Você atualiza o Manual do Desenvolvedor (`/developers`, livro `{DEV_MANUAL_BOOK_SLUG}` no App Docs) após a promoção.",
        "",
        f"- Manifest: `staging/docs-release/{version}/manifest.json`",
        f"- Candidatos: {len(candidates)} página(s)",
        "",
        "## Regras",
        "1. Atualize **apenas páginas existentes** em **PT-BR** usando as tools MCP `get_docs_page` e `upsert_docs_page` (book_slug=`manual-do-desenvolvedor`, visibility=`public`, status=`published`).",
        "2. Só altere páginas cujo **estado permanente** mudou (nova fatia, contrato/OpenAPI, arquitetura, deploy, UX).",
        "3. VitePress e `docs/en/` foram aposentados; não crie arquivos em `docs/`.",
        "4. Ao terminar, rode: `python3 scripts/sf-docs-release.py apply --version " + version + "`",
        "",
        "## Páginas candidatas",
    ]
    for cand in candidates:
        prompt_lines.append(
            f"- [ ] slug `{cand['slug']}` ({cand['title']}) — {'; '.join(cand['reasons'])}"
        )
    (out_dir / "PROMPT.md").write_text("\n".join(prompt_lines) + "\n", encoding="utf-8")

    cand_lines = [f"# Páginas candidatas — {version} (`{DEV_MANUAL_BOOK_SLUG}`)", ""]
    for cand in candidates:
        cand_lines.append(f"## {cand['slug']} — {cand['title']}")
        cand_lines.append(f"- Livro MCP: `{DEV_MANUAL_BOOK_SLUG}` · origem legada: `{cand['pt']}`")
        for reason in cand["reasons"]:
            cand_lines.append(f"- motivo: {reason}")
        cand_lines.append("")
    (out_dir / "candidatos.md").write_text("\n".join(cand_lines) + "\n", encoding="utf-8")

    print(f"[OK] Manifest gerado em {out_dir} (manifest.json, PROMPT.md, candidatos.md)")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    version = args.version.strip()
    manifest_path = STAGING_ROOT / version / "manifest.json"
    doc_task_code = None
    if manifest_path.exists():
        try:
            doc_task_code = json.loads(manifest_path.read_text(encoding="utf-8")).get("doc_task_code")
        except json.JSONDecodeError:
            pass

    if args.dry_run:
        print(f"[DRY-RUN] apply concluído para release {version} (App Docs via MCP).")
        return 0

    if doc_task_code:
        code, out, err = _run([
            sys.executable, str(DEV_TASKS_CLI), "submit", str(doc_task_code),
            "--no-verify", "--summary",
            f"Manual do Desenvolvedor ({DEV_MANUAL_BOOK_SLUG}) revisado via MCP para a release {version}.",
        ])
        print(out or err)
        if code != 0:
            print(f"[AVISO] Falha ao entregar tarefa {doc_task_code}: {err}", file=sys.stderr)
    else:
        print(f"[OK] Nenhuma doc_task_code vinculada ao manifest {version}; revisão registrada.")
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    failures: list[str] = []

    def check(name: str, cond: bool) -> None:
        if not cond:
            failures.append(name)

    tasks = [
        {"code": "AAA-111", "prod_version": "v1.2.3"},
        {"code": "BBB-222", "prod_version": "v1.2.2"},
        {"code": "CCC-333", "prod_version": None},
    ]
    rel = filter_release_tasks(tasks, "v1.2.3")
    check("filter_release_tasks: 1 tarefa", len(rel) == 1 and rel[0]["code"] == "AAA-111")
    check("filter_release_tasks: vazia p/ versão ausente", filter_release_tasks(tasks, "v9.9.9") == [])

    catalog = load_chapter_catalog()
    check("catalog: 33 guias carregados", len(catalog) == 33)

    tasks2 = [{"code": "ZZZ-999", "slice_name": "dev_tasks", "target_files": ["docs/pt-br/25-deploy-em-producao.md"]}]
    cands = map_candidates(tasks2, catalog)
    slugs = {c["slug"] for c in cands}
    check("map_candidates: slug deploy-em-producao", "deploy-em-producao" in slugs)
    check("map_candidates: slug dev-tasks-e-mcp", "dev-tasks-e-mcp" in slugs)
    check("map_candidates: motivo registrado", all(c["reasons"] for c in cands))

    man = build_manifest("v0.0.0", DOMAIN, [], "", [], "2026-01-01T00:00:00Z")
    check("build_manifest: task_count", man["task_count"] == 0)
    check("build_manifest: candidate_count", man["candidate_count"] == 0)
    check("build_manifest: version", man["version"] == "v0.0.0")
    check("build_manifest: target_book_slug", man["target_book_slug"] == DEV_MANUAL_BOOK_SLUG)

    if failures:
        print("[FAIL] selftest:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] sf-docs-release selftest: 10 verificações determinísticas aprovadas.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Atualização assistida do Manual do Desenvolvedor (App Docs / MCP) por release.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Gera o manifest da release")
    p_prep.add_argument("--version", required=True)
    p_prep.add_argument("--with-task", action="store_true", help="Cria+planeja+assume uma tarefa doc")
    p_prep.add_argument("--dry-run", action="store_true")
    p_prep.set_defaults(func=cmd_prepare)

    p_apply = sub.add_parser("apply", help="Conclui a tarefa de revisão do manual pós-release")
    p_apply.add_argument("--version", required=True)
    p_apply.add_argument("--dry-run", action="store_true")
    p_apply.add_argument("--no-commit", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    p_self = sub.add_parser("selftest", help="Verificação determinística (sem rede)")
    p_self.set_defaults(func=cmd_selftest)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
