#!/usr/bin/env python3
"""Guardrails estáticos (e smoke test opcional do Hub) para nomenclatura `sf-*` e PT-BR de skills."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SF_SLUG_RE = re.compile(r"^sf-[a-z0-9]+(?:-[a-z0-9]+)*$")

PUBLIC_VITRINE_SLUGS: frozenset[str] = frozenset(
    {
        "super-grill-me-pt-br",
        "swiss-design-pt-br",
    }
)

DEPRECATED_SLUGS: tuple[str, ...] = (
    "karpathy-guidelines",
    "api-security-best-practices",
    "postgres-best-practices",
    "pytest-skill",
    "react-vite-best-practices",
    "tanstack-query-expert",
    "radix-ui-design-system",
    "observa-softforge.redepronta.com",
    "observa-softforge",
    "softforge-ops",
    "web-proxy-ops",
    "code-review",
    "codebase-design",
    "diagnosing-bugs",
    "domain-modeling",
    "writing-for-agents",
)

DEPRECATED_HUB_SLUGS: frozenset[str] = frozenset((*DEPRECATED_SLUGS, "tdd"))

_DEPRECATED_DEV_TASKS_RE = re.compile(
    r"(?:skills/dev-tasks(?![a-z0-9_-])|(?<![a-z0-9_/-])(?<!sf-)dev-tasks(?![a-z0-9_-]))"
)

_ENGLISH_DESC_PREFIXES: tuple[str, ...] = (
    "enforces ",
    "use when ",
    "best practices ",
    "guide for ",
    "manages ",
)

FETCH_SKILL_SCRIPT = Path("/home/mol/Dev/CoreDebian/.agents/skills/skill/scripts/fetch_skill.py")


def parse_frontmatter(text: str) -> dict[str, str]:
    """Extrai chaves escalares principais (`name`, `description`) do frontmatter YAML inicial."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}

    result: dict[str, str] = {}
    i = 1
    while i < end_idx:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or raw.startswith((" ", "\t")):
            i += 1
            continue
        if ":" not in raw:
            i += 1
            continue
        key, val = raw.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in (">-", "|", ">", "|-"):
            collected: list[str] = []
            i += 1
            while i < end_idx and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                if lines[i].strip():
                    collected.append(lines[i].strip())
                i += 1
            result[key] = " ".join(collected).strip()
            continue
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        result[key] = val.strip()
        i += 1
    return result


def _scan_deprecated_refs(file_path: Path, rel_label: str) -> list[str]:
    errors: list[str] = []
    content = file_path.read_text(encoding="utf-8", errors="ignore")
    for line_no, line in enumerate(content.splitlines(), start=1):
        for old_slug in DEPRECATED_SLUGS:
            if old_slug in line:
                errors.append(
                    f"{rel_label}:{line_no}: referência ao slug depreciado '{old_slug}'"
                )
        if _DEPRECATED_DEV_TASKS_RE.search(line):
            errors.append(
                f"{rel_label}:{line_no}: referência ao slug depreciado 'dev-tasks' (use 'sf-dev-tasks')"
            )
    return errors


def validate_local_repo(root_dir: Path) -> list[str]:
    """Valida skills locais em `.agents/skills/` e referências nos arquivos de governança."""
    errors: list[str] = []
    skills_dir = root_dir / ".agents" / "skills"
    if not skills_dir.is_dir():
        return [f"Diretório de skills ausente: {skills_dir}"]

    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        errors.append(f"Nenhuma skill encontrada em {skills_dir}")

    for sdir in skill_dirs:
        slug = sdir.name
        if not SF_SLUG_RE.match(slug):
            errors.append(
                f".agents/skills/{slug}: slug fora do padrão obrigatório 'sf-<nome>'"
            )
        skill_md = sdir / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f".agents/skills/{slug}: SKILL.md ausente")
            continue

        text = skill_md.read_text(encoding="utf-8", errors="ignore")
        fm = parse_frontmatter(text)
        fm_name = fm.get("name", "")
        fm_desc = fm.get("description", "")
        if fm_name != slug:
            errors.append(
                f".agents/skills/{slug}/SKILL.md: frontmatter 'name' ({fm_name!r}) diverge do diretório '{slug}'"
            )
        if not fm_desc:
            errors.append(
                f".agents/skills/{slug}/SKILL.md: frontmatter 'description' ausente ou vazio"
            )
        elif fm_desc.lower().startswith(_ENGLISH_DESC_PREFIXES):
            errors.append(
                f".agents/skills/{slug}/SKILL.md: descrição aparentemente em inglês ({fm_desc[:40]!r})"
            )

        errors.extend(_scan_deprecated_refs(skill_md, f".agents/skills/{slug}/SKILL.md"))

    rules_dir = root_dir / ".agents" / "rules"
    if rules_dir.is_dir():
        for rule_file in sorted(rules_dir.glob("*.md")):
            errors.extend(_scan_deprecated_refs(rule_file, f".agents/rules/{rule_file.name}"))

    for gov_rel in ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md"):
        gov_path = root_dir / gov_rel
        if gov_path.is_file():
            errors.extend(_scan_deprecated_refs(gov_path, gov_rel))

    return errors


def validate_hub_items(items: list[dict[str, Any]]) -> list[str]:
    """Valida a lista de skills retornada pelo SoftForge Skills Hub."""
    errors: list[str] = []
    by_slug: dict[str, dict[str, Any]] = {}
    for item in items:
        slug = str(item.get("slug") or "").strip()
        if not slug:
            errors.append("Hub contém item com slug vazio")
            continue
        by_slug[slug] = item
        is_public = bool(item.get("is_public", False))
        if slug in DEPRECATED_HUB_SLUGS:
            errors.append(f"Hub ainda contém slug depreciado: '{slug}'")
        if not is_public and not SF_SLUG_RE.match(slug):
            errors.append(
                f"Skill privada do Hub fora do padrão 'sf-*': '{slug}'"
            )

    for pub_slug in sorted(PUBLIC_VITRINE_SLUGS):
        item = by_slug.get(pub_slug)
        if item is None:
            errors.append(f"Slug público obrigatório da vitrine ausente no Hub: '{pub_slug}'")
        elif not bool(item.get("is_public", False)):
            errors.append(f"Slug da vitrine deixou de ser público: '{pub_slug}'")

    return errors


def _run_hub_smoke_check() -> list[str]:
    if not FETCH_SKILL_SCRIPT.is_file():
        return [f"Script fetch_skill.py não encontrado em {FETCH_SKILL_SCRIPT}"]

    proc = subprocess.run(
        [sys.executable, str(FETCH_SKILL_SCRIPT), "list", "--limit", "50"],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if proc.returncode != 0:
        return [f"Falha ao listar Skills Hub: {proc.stderr.strip() or proc.stdout.strip()}"]

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return [f"JSON inválido ao listar Skills Hub: {exc}"]

    items = payload.get("items") or []
    errors = validate_hub_items(items)

    # Confirma que sf-ponytail carrega os submodos absorvidos
    proc_pony = subprocess.run(
        [sys.executable, str(FETCH_SKILL_SCRIPT), "get", "sf-ponytail"],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if proc_pony.returncode != 0:
        errors.append(f"Falha ao carregar 'sf-ponytail' no Hub: {proc_pony.stderr.strip()}")
    else:
        try:
            pony = json.loads(proc_pony.stdout)
            file_paths = {f.get("path") for f in (pony.get("files") or [])}
            for req in ("references/design.md", "references/review.md"):
                if req not in file_paths:
                    errors.append(f"Anexo absorvido ausente em 'sf-ponytail': '{req}'")
        except json.JSONDecodeError as exc:
            errors.append(f"JSON inválido ao inspecionar 'sf-ponytail': {exc}")

    return errors


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parent.parent.parent
    parser = argparse.ArgumentParser(
        description="Valida nomenclatura sf-*, PT-BR e ausência de slugs antigos de skills."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=default_root,
        help="Raiz do repositório SoftForge a validar.",
    )
    parser.add_argument(
        "--check-hub",
        action="store_true",
        help="Executa smoke test ao vivo no SoftForge Skills Hub via fetch_skill.py.",
    )
    args = parser.parse_args(argv)

    root_dir = args.root.resolve()
    errors = validate_local_repo(root_dir)
    if args.check_hub:
        errors.extend(_run_hub_smoke_check())

    if errors:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    skills_count = len([p for p in (root_dir / ".agents" / "skills").iterdir() if p.is_dir()])
    hub_suffix = " + Hub ao vivo validado" if args.check_hub else ""
    print(f"[OK] check_skill_naming: {skills_count} skills locais sf-* conformes (zero slugs antigos{hub_suffix}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
