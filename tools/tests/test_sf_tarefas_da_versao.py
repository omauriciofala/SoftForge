"""Publicação só conclui tarefas cujo commit entrou na versão publicada."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
HELPER = ROOT_DIR / "scripts" / "sf-tarefas-da-versao.py"
PUBLISH = ROOT_DIR / "scripts" / "sf-atualiza-prod.sh"
DOMAIN = "loja.exemplo.test"

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git indisponível")


def _git(repo: Path, *args: str) -> str:
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        **{f"GIT_{who}_{field}": "teste@sf.local" for who in ("AUTHOR", "COMMITTER") for field in ("NAME", "EMAIL")},
    }
    res = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env)
    return res.stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q", "-b", "master")
    shas = {"ancestral": _commit(path, "a")}
    _git(path, "checkout", "-q", "-b", "entrou")
    shas["merge"] = _commit(path, "b")
    _git(path, "checkout", "-q", "master")
    _git(path, "merge", "-q", "--no-ff", "-m", "merge", "entrou")
    shas["publicado"] = _git(path, "rev-parse", "HEAD")
    _git(path, "checkout", "-q", "-b", "fora")
    shas["fora"] = _commit(path, "c")
    _git(path, "checkout", "-q", "master")
    shas["depois"] = _commit(path, "d")
    return path, shas


def _task(sha: str | None, domain: str = DOMAIN) -> dict:
    return {"domain_target": domain, "dev_commit_sha": sha}


def _run(repo: Path, published: str, stdin: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HELPER), str(repo), published, DOMAIN], input=stdin, capture_output=True, text=True, check=False
    )


def _listing(*tasks: dict) -> str:
    return json.dumps({"tasks": list(tasks), "total": len(tasks)})


def test_so_entram_commits_contidos_na_versao(repo) -> None:
    path, shas = repo
    curto = shas["ancestral"][:7]
    res = _run(
        path,
        shas["publicado"],
        _listing(
            _task(shas["publicado"]),
            _task(shas["ancestral"]),
            _task(curto),
            _task(shas["merge"]),
            _task(shas["fora"]),
            _task(shas["depois"]),
            _task("0123456789abcdef"),
            _task(None),
            _task(""),
            _task("HEAD"),
            _task(shas["ancestral"][:6]),
            _task(shas["merge"], "outro.exemplo.test"),
        ),
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip().split(",") == [shas["publicado"], shas["ancestral"], curto, shas["merge"]]


def test_outro_dominio_e_nome_de_branch_hexadecimal_ficam_de_fora(repo) -> None:
    path, shas = repo
    _git(path, "branch", "deadbeef", shas["ancestral"])
    res = _run(path, shas["publicado"], _listing(_task(shas["merge"], "outro.exemplo.test"), _task("deadbeef")))
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == ""


def test_avisa_quando_a_lista_vem_cortada(repo) -> None:
    path, shas = repo
    res = _run(path, shas["publicado"], json.dumps({"tasks": [_task(shas["ancestral"])], "total": 2}))
    assert res.returncode == 0
    assert "lista cortada" in res.stderr


@pytest.mark.parametrize("stdin", ["", "não é json", "[]", "{}", '{"tasks": null}', '{"tasks": [1]}'])
def test_entrada_invalida_falha(repo, stdin: str) -> None:
    path, shas = repo
    res = _run(path, shas["publicado"], stdin)
    assert res.returncode != 0
    assert res.stdout == ""
    assert "erro:" in res.stderr


def test_commit_publicado_desconhecido_falha(repo) -> None:
    path, shas = repo
    res = _run(path, "0123456789abcdef", _listing(_task(shas["ancestral"])))
    assert res.returncode != 0
    assert res.stdout == ""


def _publish_function() -> str:
    script = PUBLISH.read_text(encoding="utf-8")
    start = script.index("promote_release_for_version() {")
    return script[start : script.index("\n}\n", start) + 3]


def _publish(tmp_path: Path, repo_dir: Path, listing: str, **fail: bool) -> tuple[subprocess.CompletedProcess[str], list]:
    """Roda a função do script de publicação com um dev_tasks.py falso que registra as chamadas."""
    log = tmp_path / "chamadas.jsonl"
    log.unlink(missing_ok=True)
    fake = tmp_path / "dev_tasks.py"
    fake.write_text(
        "import json, sys\n"
        f"open({str(log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1] == 'list':\n"
        f"    print({listing!r})\n"
        f"    sys.exit({int(fail.get('list_fails', False))})\n"
        "print(json.dumps({'promoted_codes': ['ABC-234']}))\n"
        f"sys.exit({int(fail.get('promote_fails', False))})\n",
        encoding="utf-8",
    )
    harness = "\n".join(
        [
            "set -euo pipefail",
            f"SRC_DIR='{ROOT_DIR}'",
            _publish_function(),
            'promote_release_for_version "$@"',
            "echo SEGUIU",
        ]
    )
    res = subprocess.run(
        ["bash", "-c", harness, "bash", str(fake), str(repo_dir), DOMAIN, "v1.0.2"], capture_output=True, text=True, check=False
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    assert res.returncode == 0, res.stdout + res.stderr
    assert "SEGUIU" in res.stdout
    return res, calls


def test_publicacao_conclui_so_os_commits_da_versao(tmp_path: Path, repo) -> None:
    path, shas = repo
    _git(path, "checkout", "-q", "--detach", shas["publicado"])
    res, calls = _publish(tmp_path, path, _listing(_task(shas["merge"]), _task(shas["depois"])))
    assert calls[0] == ["list", "--status", "review", "--limit", "10000", "--json"]
    assert calls[1] == [
        "promote-release",
        "--domain",
        DOMAIN,
        "--version",
        "v1.0.2",
        "--commits",
        shas["merge"],
        "--json",
    ]
    assert "ABC-234" in res.stdout


@pytest.mark.parametrize("caso", ["lista_vazia", "fora_da_versao", "json_invalido", "list_falha", "sem_repositorio"])
def test_publicacao_nao_chama_promote_release_sem_commits(tmp_path: Path, repo, caso: str) -> None:
    path, shas = repo
    _git(path, "checkout", "-q", "--detach", shas["publicado"])
    listing = {
        "lista_vazia": _listing(),
        "fora_da_versao": _listing(_task(shas["fora"]), _task(None)),
        "json_invalido": "Traceback",
    }.get(caso, _listing(_task(shas["ancestral"])))
    repo_dir = tmp_path / "nao_existe" if caso == "sem_repositorio" else path
    res, calls = _publish(tmp_path, repo_dir, listing, list_fails=caso == "list_falha")
    assert [c for c in calls if c[0] == "promote-release"] == []
    assert "Nenhuma tarefa" in res.stdout + res.stderr


def test_falha_no_promote_release_nao_interrompe(tmp_path: Path, repo) -> None:
    path, shas = repo
    res, _ = _publish(tmp_path, path, _listing(_task(shas["ancestral"])), promote_fails=True)
    assert "Falha no promote-release" in res.stderr


def test_core_e_satelites_usam_a_mesma_funcao() -> None:
    script = PUBLISH.read_text(encoding="utf-8")
    calls = [line.strip() for line in script.splitlines() if line.strip().startswith('promote_release_for_version "')]
    assert len(calls) == 2
    assert '"${PROD_DIR}" "${DOMAIN}"' in calls[0]
    assert '"${sat_prod}" "${sat_domain}"' in calls[1]
    assert script.replace(_publish_function(), "").count('dev_tasks.py" promote-release') == 0
