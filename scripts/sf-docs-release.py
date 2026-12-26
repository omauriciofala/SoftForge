#!/usr/bin/env python3
"""
sf-docs-release.py — Geração assistida da documentação do Manual do Desenvolvedor por release.

Passo pós-promoção do comando `/sf-atualiza-prod`. Agrega a atividade de TODAS as tarefas
promovidas em uma release (`dev_tasks` com `prod_version == vX.Y.Z`) + o `git diff` da faixa de tags,
mapeia `target_files`/`slice_name` + arquivos alterados -> capítulos candidatos do livro `manual-do-desenvolvedor` (App Docs,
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
DOMAIN = "sf.redepronta.com"
DEV_MANUAL_BOOK_SLUG = "manual-do-desenvolvedor"

# Arquivos alterados na release -> página do manual (testes não contam).
PATH_PAGE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"/slices/dev_tasks/|/features/(dev_tasks|solicitacoes)/"), "dev-tasks-e-mcp"),
    (re.compile(r"/slices/[^/]+/mcp(_tools)?\.py$|/slices/mcp/"), "servidor-mcp-nativo"),
    (re.compile(r"/slices/design_studio/|/features/design_[^/]+/"), "design-system-tabler"),
]
TEST_PATH_RE = re.compile(r"/(tests|__tests__)/")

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


def map_changed_files(changed_files: list[str], catalog: list[dict]) -> list[dict]:
    """Mapeia os arquivos alterados na faixa de tags -> páginas candidatas."""
    chapters = {chapter["slug"]: chapter for chapter in catalog}
    hits: dict[str, list[str]] = {}
    for path in changed_files:
        if TEST_PATH_RE.search(path):
            continue
        for pattern, slug in PATH_PAGE_RULES:
            if slug in chapters and pattern.search(path):
                hits.setdefault(slug, []).append(path)
    acc: dict = {}
    for slug, paths in hits.items():
        _add_candidate(acc, chapters[slug], f"diff: {len(paths)} arquivo(s) alterado(s) (ex.: {paths[0]})")
    return list(acc.values())


def map_seed_changes(before: str, after: str, catalog: list[dict]) -> list[dict]:
    """Páginas cujo conteúdo mudou no seed do manual entre duas versões do JSON."""
    try:
        old, new = (
            {pg["slug"]: pg for pg in json.loads(raw).get("pages") or []} for raw in (before, after)
        )
    except (json.JSONDecodeError, KeyError):
        return []
    acc: dict = {}
    for chapter in catalog:
        slug = chapter["slug"]
        if slug in new and new[slug] != old.get(slug):
            _add_candidate(acc, chapter, "diff: conteúdo alterado no seed do manual")
    return list(acc.values())


def merge_candidates(*groups: list[dict]) -> list[dict]:
    """Une listas de candidatas pelo slug, somando os motivos."""
    acc: dict = {}
    for cand in (c for group in groups for c in group):
        for reason in cand["reasons"]:
            _add_candidate(acc, cand, reason)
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


def _git(*args: str) -> str:
    code, out, _ = _run(["git", "-C", str(ROOT_DIR), *args])
    return out if code == 0 else ""


def release_range(version: str) -> tuple[str, str] | None:
    """Par (tag anterior, tag da release), ou None quando a faixa não existe."""
    tags = _git("tag", "-l", "v*", "--sort=-v:refname").split()
    if version not in tags or tags.index(version) + 1 >= len(tags):
        return None
    return tags[tags.index(version) + 1], version


def resolve_release_ref_sha(version: str) -> str:
    """Resolve o SHA curto de referência da release (tag direta -> tag-raiz vX.Y -> HEAD)."""
    sha = _git("rev-parse", "--short", f"{version}^{{commit}}")
    if sha:
        return sha
    parts = version.lstrip("vV").split(".")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        root_tag = f"v{parts[0]}.{parts[1]}"
        sha = _git("rev-parse", "--short", f"{root_tag}^{{commit}}")
        if sha:
            return sha
    return _git("rev-parse", "--short", "HEAD")


def task_commit_candidates(tasks: list[dict], catalog: list[dict]) -> list[dict]:
    """Deriva páginas candidatas a partir dos commits das tarefas quando não há tag de patch."""
    changed: list[str] = []
    seen_shas: set[str] = set()
    for task in tasks:
        sha = str(task.get("dev_commit_sha") or "").strip()
        if not sha or sha in seen_shas:
            continue
        seen_shas.add(sha)
        files = _git("show", "--pretty=", "--name-only", sha).splitlines()
        changed.extend(f for f in files if f.strip())
    if not changed:
        return []
    return map_changed_files(changed, catalog)


def diff_candidates(tag_range: tuple[str, str], catalog: list[dict]) -> list[dict]:
    """Candidatas vindas do diff da release: regras de caminho + seed do manual."""
    prev, version = tag_range
    changed = _git("diff", "--name-only", f"{prev}..{version}").splitlines()
    candidates = map_changed_files(changed, catalog)
    seed = SEED_MANUAL_PATH.relative_to(ROOT_DIR).as_posix()
    if seed in changed:
        seed_pages = map_seed_changes(_git("show", f"{prev}:{seed}"), _git("show", f"{version}:{seed}"), catalog)
        candidates = merge_candidates(candidates, seed_pages)
    return candidates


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


def read_manifest(version: str) -> dict:
    try:
        return json.loads((STAGING_ROOT / version / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def doc_task_title(version: str) -> str:
    return f"Docs pos-release {version}: revisar Manual do Desenvolvedor (App Docs)"


def _dev_tasks_json(*args: str) -> dict | None:
    """Executa o DevTasks com --json; None em falha ou saída inválida."""
    code, out, err = _run([sys.executable, str(DEV_TASKS_CLI), *args, "--json"])
    if code != 0:
        print(f"[AVISO] dev_tasks {args[0]} falhou: {err or out}", file=sys.stderr)
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        print(f"[AVISO] dev_tasks {args[0]} devolveu saída inválida.", file=sys.stderr)
        return None


def provision_doc_task(version: str, manifest: dict) -> str | None:
    """Reaproveita ou cria+assume a tarefa expressa de docs da release (uma por versão)."""
    title = doc_task_title(version)
    listing = _dev_tasks_json("list", "--limit", "500")
    if listing is None:
        return None  # sem a lista não há como garantir tarefa única
    task = next(
        (
            t for t in listing.get("tasks", [])
            if t.get("title") == title and t.get("status") not in ("cancelled", "failed")
        ),
        None,
    )
    if task is None:
        slugs = ", ".join(c["slug"] for c in manifest.get("candidates", [])) or "nenhuma"
        instruction = (
            f"Atualizar as páginas afetadas do livro '{DEV_MANUAL_BOOK_SLUG}' no App Docs "
            f"(via ferramentas MCP `get_docs_page` e `upsert_docs_page`) para a release {version} "
            f"(ver staging/docs-release/{version}/manifest.json). Candidatas: {slugs}. Conteúdo 100% PT-BR."
        )
        task = _dev_tasks_json(
            "create", "--title", title, "--project", DOMAIN, "--slice", "docs", "--task-type", "doc",
            "--priority", "medium", "--mode", "express", "--initial-status", "new",
            "--instruction", instruction,
            "--target-files", SEED_MANUAL_PATH.relative_to(ROOT_DIR).as_posix(),
            "--criteria", f"Páginas afetadas atualizadas em PT-BR no livro {DEV_MANUAL_BOOK_SLUG} via MCP",
            "--verify-cmd", "python3 scripts/sf-docs-release.py selftest",
        )
    if not task or not task.get("code"):
        return None
    task_code = str(task["code"])
    if task.get("status") in ("new", "draft", "planned", "blocked"):
        code, out, err = _run(
            [sys.executable, str(DEV_TASKS_CLI), "claim", task_code, "--agent", "sf-docs-release"]
        )
        if code != 0:
            print(f"[AVISO] Tarefa {task_code} vinculada, mas não assumida: {err or out}", file=sys.stderr)
    return task_code


def cmd_prepare(args: argparse.Namespace) -> int:
    version = args.version.strip()
    if not version:
        print("[ERRO] --version é obrigatório.", file=sys.stderr)
        return 2

    catalog = load_chapter_catalog()
    tasks = fetch_release_tasks(version)
    tag_range = release_range(version)
    diff_stat = _git("diff", "--stat", "..".join(tag_range)) if tag_range else ""
    extra_candidates = diff_candidates(tag_range, catalog) if tag_range else task_commit_candidates(tasks, catalog)
    candidates = merge_candidates(
        map_candidates(tasks, catalog),
        extra_candidates,
    )
    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = build_manifest(version, DOMAIN, tasks, diff_stat, candidates, generated_at)

    out_dir = STAGING_ROOT / version
    print(f"[sf-docs-release] Release {version}: {len(tasks)} tarefa(s), {len(candidates)} capítulo(s) candidato(s).")
    for cand in candidates:
        print(f"  - {cand['slug']} ({cand['pt']}) <- {'; '.join(cand['reasons'])}")

    if args.dry_run:
        print(f"[DRY-RUN] Manifest NÃO escrito. Destino: {out_dir}")
        return 0

    doc_task_code = read_manifest(version).get("doc_task_code")
    task_failed = False
    if args.with_task and not doc_task_code:
        doc_task_code = provision_doc_task(version, manifest)
        task_failed = not doc_task_code
    if doc_task_code:
        manifest["doc_task_code"] = doc_task_code
        print(f"[OK] Tarefa de docs vinculada: {doc_task_code}")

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
    if task_failed:
        print("[ERRO] A tarefa de docs não foi criada; rode prepare --with-task de novo.", file=sys.stderr)
        return 1
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    version = args.version.strip()
    doc_task_code = read_manifest(version).get("doc_task_code")

    if args.dry_run:
        print(f"[DRY-RUN] apply da release {version}: tarefa {doc_task_code or 'não vinculada'}.")
        return 0
    if not doc_task_code:
        print(f"[OK] Nenhuma doc_task_code vinculada ao manifest {version}; revisão registrada.")
        return 0

    task = _dev_tasks_json("get", str(doc_task_code))
    if task is None:
        return 1
    status = task.get("status")
    if status == "completed":
        print(f"[OK] Tarefa {doc_task_code} já estava concluída.")
        return 0

    summary = f"Manual do Desenvolvedor ({DEV_MANUAL_BOOK_SLUG}) revisado via MCP para a release {version}."
    steps: list[list[str]] = []
    if status != "review":
        # A revisão é feita via MCP, sem commit próprio: resolve o commit pela tag/tag-raiz da release.
        sha = resolve_release_ref_sha(version)
        if not sha:
            print(f"[ERRO] Commit/tag de referência para {version} não encontrado; tarefa {doc_task_code} segue aberta.", file=sys.stderr)
            return 1
        steps.append(["submit", str(doc_task_code), "--no-verify", "--commit", sha, "--summary", summary])
    # Páginas já publicadas pelo MCP: não há promoção posterior que conclua a tarefa.
    steps.append(["approve", str(doc_task_code), "--author", "sf-docs-release", "--note", summary])
    for step in steps:
        code, out, err = _run([sys.executable, str(DEV_TASKS_CLI), *step])
        if code != 0:
            print(f"[ERRO] {step[0]} da tarefa {doc_task_code} falhou: {err or out}", file=sys.stderr)
            return 1
    print(f"[OK] Tarefa {doc_task_code} concluída (release {version}).")
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    failures: list[str] = []

    total = 0

    def check(name: str, cond: bool) -> None:
        nonlocal total
        total += 1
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

    changed = [
        "apps/api/src/slices/dev_tasks/service.py",
        "apps/api/src/slices/design_studio/mcp.py",
        "SECURITY.md",
    ]
    diff_slugs = {c["slug"] for c in map_changed_files(changed, catalog)}
    check(
        "map_changed_files: páginas por caminho",
        diff_slugs == {"dev-tasks-e-mcp", "servidor-mcp-nativo", "design-system-tabler"},
    )
    check(
        "map_changed_files: ignora testes e SECURITY.md",
        map_changed_files(["SECURITY.md", "apps/api/src/slices/dev_tasks/tests/test_x.py"], catalog) == [],
    )
    seed_before = json.dumps({"pages": [{"slug": "versionamento-e-releases", "content_md": "a"}, {"slug": "inicio-rapido"}]})
    seed_after = json.dumps({"pages": [{"slug": "versionamento-e-releases", "content_md": "b"}, {"slug": "inicio-rapido"}]})
    check(
        "map_seed_changes: só a página alterada",
        [c["slug"] for c in map_seed_changes(seed_before, seed_after, catalog)] == ["versionamento-e-releases"],
    )
    merged = merge_candidates(cands, map_changed_files(changed, catalog))
    dev_page = [c for c in merged if c["slug"] == "dev-tasks-e-mcp"]
    check("merge_candidates: sem duplicar e com os dois motivos", len(dev_page) == 1 and len(dev_page[0]["reasons"]) == 2)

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
    print(f"[OK] sf-docs-release selftest: {total} verificações determinísticas aprovadas.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Atualização assistida do Manual do Desenvolvedor (App Docs / MCP) por release.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Gera o manifest da release")
    p_prep.add_argument("--version", required=True)
    p_prep.add_argument("--with-task", action="store_true", help="Vincula a tarefa de docs da release (cria e assume se não existir)")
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
