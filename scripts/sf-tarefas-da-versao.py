#!/usr/bin/env python3
"""Lista os commits das tarefas em homologação que entraram na versão publicada.

Uso:
    dev_tasks.py list --status review --json | sf-tarefas-da-versao.py REPO COMMIT DOMINIO

Imprime, separados por vírgula, os `dev_commit_sha` das tarefas do domínio que são
o commit publicado ou ancestrais dele. Saída vazia significa que nenhuma entrou.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

SHA_RE = re.compile(r"[0-9a-f]{7,40}")


def _git(repo: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)


def _resolve_commit(repo: str, ref: str) -> str | None:
    res = _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return res.stdout.strip() if res.returncode == 0 else None


def commits_in_version(repo: str, published: str, domain: str, tasks: list[dict]) -> list[str]:
    head = _resolve_commit(repo, published)
    if head is None:
        raise ValueError(f"commit publicado '{published}' não encontrado em {repo}")

    found: list[str] = []
    for task in tasks:
        if task.get("domain_target") != domain:
            continue
        sha = str(task.get("dev_commit_sha") or "").strip().lower()
        if not SHA_RE.fullmatch(sha) or sha in found:
            continue
        full = _resolve_commit(repo, sha)
        # Uma branch ou tag com nome hexadecimal não vale como o commit da tarefa.
        if full is None or not full.startswith(sha):
            continue
        res = _git(repo, "merge-base", "--is-ancestor", full, head)
        if res.returncode == 0:
            found.append(sha)
        elif res.returncode != 1:
            raise ValueError(f"git merge-base falhou em {repo}: {res.stderr.strip()}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("uso: sf-tarefas-da-versao.py REPO COMMIT DOMINIO", file=sys.stderr)
        return 2
    repo, published, domain = argv
    try:
        payload = json.load(sys.stdin)
        tasks = payload["tasks"]
        if not isinstance(tasks, list) or not all(isinstance(t, dict) for t in tasks):
            raise ValueError("'tasks' não é uma lista de tarefas")
        total = payload.get("total")
        if isinstance(total, int) and total > len(tasks):
            print(
                f"aviso: lista cortada ({len(tasks)} de {total}); as demais continuam em homologação",
                file=sys.stderr,
            )
        commits = commits_in_version(repo, published, domain, tasks)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"erro: não foi possível conferir as tarefas da versão: {exc!r}", file=sys.stderr)
        return 1
    print(",".join(commits))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
