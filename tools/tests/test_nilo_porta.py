"""Travas da porta do Nilo: o que ela recusa e o que exige antes de se atualizar."""

from __future__ import annotations

import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "agy1" / "nilo-porta.py"
COMMIT = "a" * 40
NEW = b"import sys\nprint('versao nova')\nsys.exit(0)\n"


@pytest.fixture
def porta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("nilo_porta", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "PASTA", tmp_path / "estado")
    monkeypatch.setattr(module, "EM_USO", tmp_path / "lib" / "nilo-porta.py")
    monkeypatch.setattr(module.syslog, "syslog", lambda *_: None)
    return module


def github(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, *, master: str = COMMIT, api: str = "success",
           merged_by: str = "omauriciofala", merge_sha: str = COMMIT, code: bytes = NEW) -> None:
    def baixar(url: str) -> Any:
        if "check-runs" in url:
            return {"check_runs": [{"name": "api", "conclusion": api}, {"name": "web", "conclusion": "success"}]}
        if url.endswith("/pulls"):
            return [{"number": 7, "merge_commit_sha": merge_sha}]
        assert url.endswith("/pulls/7")
        return {"merged_by": {"login": merged_by}}

    monkeypatch.setattr(porta, "baixar", baixar)
    monkeypatch.setattr(porta, "saida", lambda *_: f"{master}\trefs/heads/master")
    monkeypatch.setattr(porta.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(code))


def ask(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, command: str) -> int:
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    return int(porta.main())


@pytest.mark.parametrize("command", [
    "", "ls /", "estado; id", "atualizar master", f"atualizar {COMMIT} extra", "executar-em softforge",
    "executar-em softforge 'a b'", "executar-em 'x;id' agy0", "executar-em --help agy0", "executar-em softforge -x",
    "criar-nilo outro@exemplo.com",
])
def test_recusa_fora_da_lista(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    monkeypatch.setattr(porta, "na_api", lambda *_: pytest.fail("não podia executar"))
    assert ask(porta, monkeypatch, command) == 2


def test_executar_em_passa_argumentos_e_nao_codigo(porta: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(porta, "na_api", lambda _program, *args: calls.append(args) or 0)
    assert ask(porta, monkeypatch, "executar-em softforge agy0") == 0
    assert calls == [("softforge", "agy0")]


def test_criar_nilo_nao_expoe_a_senha(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
    password = "s" * 43
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        calls.append((cmd, kwargs))
        return porta.subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(porta.subprocess, "run", run)
    monkeypatch.setattr(porta.sys, "stdin", io.StringIO(password + "\n"))
    assert ask(porta, monkeypatch, "criar-nilo") == 0
    [(cmd, kwargs)] = calls
    assert kwargs["env"]["SENHA_NILO"] == password
    assert password not in " ".join(cmd) + kwargs["input"] + (porta.PASTA / "registro.log").read_text() + capfd.readouterr().out


@pytest.mark.parametrize("password", ["", "curta", "a" * 31, "a" * 40 + " b"])
def test_criar_nilo_recusa_senha_fraca(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, password: str) -> None:
    monkeypatch.setattr(porta.subprocess, "run", lambda *_, **__: pytest.fail("não podia executar"))
    monkeypatch.setattr(porta.sys, "stdin", io.StringIO(password + "\n"))
    assert ask(porta, monkeypatch, "criar-nilo") == 3


def test_modulos_do_nilo_sao_os_do_agentico(porta: ModuleType) -> None:
    source = (SCRIPT.parents[2] / "apps/web/src/features/workspaces/accessScope.ts").read_text()
    block = re.search(r"AGENTICO_MODULES = \[(.*?)\]", source, re.DOTALL)
    mine = re.search(r"MODULOS = \[(.*?)\]", porta.USUARIO_DO_NILO, re.DOTALL)
    assert block and mine
    assert re.findall(r'"([^"]+)"', mine[1]) == re.findall(r'"([^"]+)"', block[1])


def test_atualiza_com_merge_do_mantenedor(porta: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    github(porta, monkeypatch)
    assert ask(porta, monkeypatch, f"atualizar {COMMIT}") == 0
    assert porta.EM_USO.read_bytes() == NEW
    assert list(porta.EM_USO.parent.iterdir()) == [porta.EM_USO]


@pytest.mark.parametrize("change", [
    {"master": "b" * 40}, {"api": "failure"}, {"merged_by": "claudio-dev-sf[bot]"}, {"merge_sha": "b" * 40},
    {"code": b"isto nao e python ("}, {"code": b"raise SystemExit(1)"},
])
def test_nao_atualiza_e_mantem_a_anterior(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]) -> None:
    github(porta, monkeypatch, **change)
    porta.EM_USO.parent.mkdir(parents=True)
    porta.EM_USO.write_bytes(b"anterior")
    assert ask(porta, monkeypatch, f"atualizar {COMMIT}") == 3
    assert porta.EM_USO.read_bytes() == b"anterior"
    assert list(porta.EM_USO.parent.iterdir()) == [porta.EM_USO]


def test_copia_fixa_passa_o_pedido_a_versao_em_uso(porta: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    porta.EM_USO.parent.mkdir(parents=True)
    porta.EM_USO.write_bytes(NEW)

    def execv(_: str, args: list[str]) -> None:
        raise SystemExit(args[-1])

    monkeypatch.setattr(porta.os, "execv", execv)
    with pytest.raises(SystemExit, match="nilo-porta.py"):
        ask(porta, monkeypatch, "estado")
