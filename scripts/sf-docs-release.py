#!/usr/bin/env python3
"""
sf-docs-release.py — Geração assistida da documentação do manual (/docs) por release.

Passo pós-promoção do comando /sf-atualiza-prod. Agrega a atividade de TODAS as tarefas
promovidas em uma release (dev_tasks com `prod_version == vX.Y.Z`) + o diff da faixa de tags,
mapeia `target_files`/`slice_name` -> capítulos candidatos do manual e produz um *manifest*
que habilita um subagente (skill `sf-docs-release`) a atualizar APENAS os capítulos afetados
(PT + EN). Não toca produção.

Subcomandos:
  prepare --version vX.Y.Z [--with-task] [--dry-run]   Gera o manifest em staging/docs-release/<v>/
  apply   --version vX.Y.Z [--dry-run] [--no-commit]   Sincroniza o portal e commita os capítulos
  selftest                                             Verificação determinística (sem rede)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEV_TASKS_CLI = ROOT_DIR / "tools" / "scripts" / "dev_tasks.py"
SYNC_DOCS = ROOT_DIR / "tools" / "scripts" / "sync_docs_portal.py"
STAGING_ROOT = ROOT_DIR / "staging" / "docs-release"
DOCS_PT = ROOT_DIR / "docs" / "pt-br"
DOCS_EN = ROOT_DIR / "docs" / "en"
DOCS_DATA = ROOT_DIR / "apps" / "web" / "src" / "features" / "docs" / "docsData.ts"
DOMAIN = "softforge.redepronta.com"


# --------------------------------------------------------------------------- #
# Catálogo de capítulos (fonte única: sync_docs_portal.CHAPTER_CATALOG)
# --------------------------------------------------------------------------- #
def load_chapter_catalog() -> list[dict]:
    spec = importlib.util.spec_from_file_location("sync_docs_portal", SYNC_DOCS)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Não foi possível carregar {SYNC_DOCS}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [
        {"pt": pt, "en": en, "slug": slug, "cat_pt": cpt, "cat_en": cen}
        for pt, en, slug, cpt, cen in module.CHAPTER_CATALOG
    ]


# --------------------------------------------------------------------------- #
# Lógica pura (coberta pelo selftest)
# --------------------------------------------------------------------------- #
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
    key = chapter["pt"]
    entry = acc.setdefault(
        key,
        {"slug": chapter["slug"], "pt": chapter["pt"], "en": chapter["en"], "reasons": []},
    )
    if reason not in entry["reasons"]:
        entry["reasons"].append(reason)


def map_candidates(tasks: list[dict], catalog: list[dict], docs_pt_dir: Path) -> list[dict]:
    """Mapeia tarefas -> capítulos candidatos.

    Sinais fortes apenas (alta precisão): (a) arquivo-alvo direto em `docs/{pt-br,en}/`
    e (b) nome da slice presente no nome/slug do capítulo. Menção genérica no conteúdo é
    deliberadamente ignorada para não inflar a lista de candidatos.
    """
    acc: dict = {}
    for task in tasks:
        code = task.get("code") or ""
        slice_name = task.get("slice_name") or ""
        targets = task.get("target_files") or []

        for tf in targets:
            norm = str(tf).replace("\\", "/")
            fname = norm.rsplit("/", 1)[-1]
            for chapter in catalog:
                if chapter["pt"] == fname:
                    _add_candidate(acc, chapter, f"{code}: arquivo-alvo direto ({norm})")
                elif chapter["en"] == fname:
                    _add_candidate(acc, chapter, f"{code}: arquivo-alvo direto ({norm})")

        tokens = _slice_tokens(slice_name)
        if tokens:
            for chapter in catalog:
                hay_name = _norm(f"{chapter['pt']} {chapter['slug']}")
                if any(_norm(tok) in hay_name for tok in tokens):
                    _add_candidate(acc, chapter, f"{code}: slice '{slice_name}' no nome do capítulo")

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


# --------------------------------------------------------------------------- #
# Integrações (git / CLI dev_tasks)
# --------------------------------------------------------------------------- #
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
    code, out, err = _run([sys.executable, str(DEV_TASKS_CLI), "list", "--json", "--status", "completed", "--limit", "500"])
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
    """Cria+planeja+assume uma tarefa doc/infra para o subagente (marcador do safety-gate)."""
    candidates = manifest.get("candidates", [])
    target_files = [c["pt"] for c in candidates] + [c["en"] for c in candidates]
    if not target_files:
        target_files = ["docs/pt-br/01-inicio-rapido.md"]
    title = f"Docs pos-release {version}: revisar capitulos afetados do manual"
    instruction = (
        f"Atualizar os capitulos do manual /docs afetados pela release {version} "
        f"(ver staging/docs-release/{version}/manifest.json). Apenas capítulos existentes, PT + EN."
    )
    code, out, err = _run([
        sys.executable, str(DEV_TASKS_CLI), "create",
        "--title", title, "--slice", "infra", "--task-type", "doc", "--priority", "medium",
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
    plan_md = f"Atualizar capítulos do manual afetados pela release {version}. Candidatos: {', '.join(c['pt'] for c in candidates) or 'n/d'}."
    _run([
        sys.executable, str(DEV_TASKS_CLI), "plan", str(task_code),
        "--plan-markdown", plan_md,
        "--target-files", ",".join(target_files),
        "--criteria", "Capítulos afetados atualizados em PT e EN,Portal /docs sincronizado (docsData.ts)",
        "--verify-cmd", "python3 tools/scripts/sync_docs_portal.py",
        "--author", "sf-docs-release",
    ])
    _run([sys.executable, str(DEV_TASKS_CLI), "claim", str(task_code), "--agent", "sf-docs-release"])
    return str(task_code)


# --------------------------------------------------------------------------- #
# Subcomandos
# --------------------------------------------------------------------------- #
def cmd_prepare(args: argparse.Namespace) -> int:
    version = args.version.strip()
    if not version:
        print("[ERRO] --version é obrigatório.", file=sys.stderr)
        return 2

    catalog = load_chapter_catalog()
    tasks = fetch_release_tasks(version)
    diff_stat = git_diff_stat(version)
    candidates = map_candidates(tasks, catalog, DOCS_PT)
    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = build_manifest(version, DOMAIN, tasks, diff_stat, candidates, generated_at)

    out_dir = STAGING_ROOT / version
    print(f"[sf-docs-release] Release {version}: {len(tasks)} tarefa(s), {len(candidates)} capítulo(s) candidato(s).")
    for cand in candidates:
        print(f"  - {cand['pt']}  <- {'; '.join(cand['reasons'])}")

    if args.with_task and not args.dry_run:
        task_code = provision_doc_task(version, manifest)
        if task_code:
            manifest["doc_task_code"] = task_code
            print(f"  Tarefa de docs provisionada: {task_code}")

    if args.dry_run:
        print(f"[DRY-RUN] Manifest NÃO escrito. Destino: {out_dir}")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    prompt_lines = [
        f"# Docs pós-release {version} — instruções do subagente",
        "",
        "Você atualiza o manual público `/docs` do SoftForge após a promoção.",
        "",
        f"- Manifest: `staging/docs-release/{version}/manifest.json`",
        f"- Candidatos: {len(candidates)} capítulo(s)",
        "",
        "## Regras",
        "1. Atualize **apenas capítulos existentes** (PT + EN). Não crie capítulo novo.",
        "2. Só altere capítulos cujo **estado permanente** mudou (nova fatia, contrato/OpenAPI, arquitetura, deploy, UX).",
        "3. Desconsidere candidatos que não mudaram o estado permanente.",
        "4. Ao terminar, rode: `python3 scripts/sf-docs-release.py apply --version " + version + "`",
        "",
        "## Capítulos candidatos",
    ]
    for cand in candidates:
        prompt_lines.append(f"- [ ] `docs/pt-br/{cand['pt']}` / `docs/en/{cand['en']}` — {'; '.join(cand['reasons'])}")
    (out_dir / "PROMPT.md").write_text("\n".join(prompt_lines) + "\n", encoding="utf-8")

    cand_lines = [f"# Capítulos candidatos — {version}", ""]
    for cand in candidates:
        cand_lines.append(f"## {cand['pt']}")
        cand_lines.append(f"- EN: `{cand['en']}` · slug: `{cand['slug']}`")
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

    code, out, err = _run([sys.executable, str(SYNC_DOCS)])
    print(out or err)
    if code != 0:
        print("[ERRO] sync_docs_portal.py falhou.", file=sys.stderr)
        return 1

    if args.dry_run:
        print("[DRY-RUN] apply concluído sem commit.")
        return 0

    paths = ["docs/", "apps/web/src/features/docs/docsData.ts"]
    _run(["git", "-C", str(ROOT_DIR), "add", *paths])
    status_code, status_out, _ = _run(["git", "-C", str(ROOT_DIR), "status", "--porcelain", *paths])
    if status_code == 0 and not status_out.strip():
        print("[INFO] Nenhuma alteração em docs/ para commitar.")
        return 0
    if args.no_commit:
        print("[INFO] --no-commit ativo; alterações deixadas no working tree.")
        return 0

    suffix = f" ({doc_task_code})" if doc_task_code else ""
    msg = f"docs(release): atualizar manual pos-release {version}{suffix}"
    ccode, cout, cerr = _run(["git", "-C", str(ROOT_DIR), "commit", "-m", msg])
    print(cout or cerr)
    if ccode != 0:
        print("[ERRO] Commit falhou.", file=sys.stderr)
        return 1
    if doc_task_code:
        _run([
            sys.executable, str(DEV_TASKS_CLI), "submit", doc_task_code,
            "--commit", "HEAD", "--summary", f"Manual /docs atualizado para a release {version}.",
        ])
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    failures: list[str] = []

    def check(name: str, cond: bool) -> None:
        if not cond:
            failures.append(name)

    # filter_release_tasks
    tasks = [
        {"code": "AAA-111", "prod_version": "v1.2.3"},
        {"code": "BBB-222", "prod_version": "v1.2.2"},
        {"code": "CCC-333", "prod_version": None},
    ]
    rel = filter_release_tasks(tasks, "v1.2.3")
    check("filter_release_tasks: 1 tarefa", len(rel) == 1 and rel[0]["code"] == "AAA-111")
    check("filter_release_tasks: vazia p/ versão ausente", filter_release_tasks(tasks, "v9.9.9") == [])

    # map_candidates: arquivo-alvo direto
    catalog = [
        {"pt": "22-fatia-dev-tasks-e-mcp-para-ia.md", "en": "22-dev-tasks-slice-and-ai-mcp.md", "slug": "dev-tasks", "cat_pt": "x", "cat_en": "y"},
        {"pt": "25-deploy-em-producao.md", "en": "25-production-deployment.md", "slug": "deploy", "cat_pt": "x", "cat_en": "y"},
    ]
    tasks2 = [{"code": "ZZZ-999", "slice_name": "dev_tasks", "target_files": ["docs/pt-br/25-deploy-em-producao.md"]}]
    cands = map_candidates(tasks2, catalog, DOCS_PT)
    pt_names = {c["pt"] for c in cands}
    check("map_candidates: arquivo-alvo direto", "25-deploy-em-producao.md" in pt_names)
    check("map_candidates: slice dev_tasks", "22-fatia-dev-tasks-e-mcp-para-ia.md" in pt_names)
    check("map_candidates: motivo registrado", all(c["reasons"] for c in cands))

    # build_manifest vazio
    man = build_manifest("v0.0.0", DOMAIN, [], "", [], "2026-01-01T00:00:00Z")
    check("build_manifest: task_count", man["task_count"] == 0)
    check("build_manifest: candidate_count", man["candidate_count"] == 0)
    check("build_manifest: version", man["version"] == "v0.0.0")

    if failures:
        print("[FAIL] selftest:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] sf-docs-release selftest: 8 verificações determinísticas aprovadas.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Geração assistida da documentação do manual por release.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Gera o manifest da release")
    p_prep.add_argument("--version", required=True)
    p_prep.add_argument("--with-task", action="store_true", help="Cria+planeja+assume uma tarefa doc/infra")
    p_prep.add_argument("--dry-run", action="store_true")
    p_prep.set_defaults(func=cmd_prepare)

    p_apply = sub.add_parser("apply", help="Sincroniza o portal e commita os capítulos")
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
