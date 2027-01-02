"""Travas da porta do Nilo: o que ela recusa e o que exige antes de se atualizar."""

from __future__ import annotations

import importlib.util
import io
import json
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
    "criar-nilo outro@exemplo.com", "acesso-nilo outro@exemplo.com", "acesso-nilo terminal", "publicar-satelite rdo", f"publicar-satelite carroz {COMMIT}",
    f"publicar-satelite ../rdo {COMMIT}", f"publicar-satelite rdo {COMMIT} agora", "publicar-satelite rdo master",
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


def test_acesso_nilo_vai_sem_argumentos(porta: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(porta, "na_api", lambda *args: calls.append(args) or 0)
    assert ask(porta, monkeypatch, "acesso-nilo") == 0
    assert calls == [(porta.ACESSO_DO_NILO,)]
    for program in (porta.ACESSO_DO_NILO, porta.USUARIO_DO_NILO):
        assert program.startswith(porta.DADOS_DO_NILO)
        compile(program, "programa", "exec")


def test_modulos_do_nilo_sao_os_do_perfil_agentico(porta: ModuleType) -> None:
    source = (SCRIPT.parents[2] / "apps/web/src/features/workspaces/accessScope.ts").read_text()
    block = re.search(r"AGENTICO_MODULES = \[(.*?)\]", source, re.DOTALL)
    mine = re.search(r"MODULOS = \[(.*?)\]", porta.USUARIO_DO_NILO, re.DOTALL)
    assert block and mine
    agentico = re.findall(r'"([^"]+)"', block[1])
    assert "terminal" not in agentico
    assert re.findall(r'"([^"]+)"', mine[1]) == agentico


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


def satellite(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, master: str = COMMIT,
              checks: tuple[str | None, ...] = (), merged_by: str = "omauriciofala", merge_sha: str = COMMIT,
              live: str = COMMIT) -> list[dict[str, Any]]:
    """Produção falsa: o script de publicação só registra o que recebeu."""
    prod = tmp_path / "prod"
    (prod / "deploy").mkdir(parents=True)
    (prod / "deploy/satellites.json").write_text(json.dumps({"satellites": [
        {"slug": slug, "domain": f"{slug}.exemplo.com", "prod_path": f"/www/{slug}"} for slug in ("carroz", "rdo", "conversa")]}))
    runs: list[dict[str, Any]] = []

    def saida(*cmd: str) -> str:
        if cmd[0] == "git":
            assert cmd[2] == "/www/rdo"
            return f"{master}\trefs/heads/master" if "ls-remote" in cmd else live
        path = cmd[-1]
        assert path.startswith("repos/omauriciofala/rdo.exemplo.com/")
        if "check-runs" in path:
            return json.dumps({"check_runs": [{"name": "web", "conclusion": c} for c in checks]})
        if path.endswith(f"/commits/{COMMIT}/pulls"):
            return json.dumps([{"number": 2, "merge_commit_sha": merge_sha}])
        assert path.endswith("/pulls/2")
        return json.dumps({"merged_by": {"login": merged_by}})

    class Popen:
        returncode = 0

        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            manifest = json.loads(Path(kwargs["env"]["SATELLITES_MANIFEST"]).read_text())
            runs.append({"cmd": cmd, "only": kwargs["env"]["SF_ONLY_SATELLITES"], "slugs": [s["slug"] for s in manifest["satellites"]]})

        def poll(self) -> int:
            return 0

    monkeypatch.setattr(porta, "PROD", str(prod))
    monkeypatch.setattr(porta, "saida", saida)
    monkeypatch.setattr(porta.subprocess, "Popen", Popen)
    monkeypatch.setattr(porta.subprocess, "run", lambda *_, **__: pytest.fail("satélite não mexe no banco"))
    return runs


@pytest.mark.parametrize("checks", [(), ("success",), ("success", "skipped")])
def test_publica_so_o_satelite_pedido(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, checks: tuple[str, ...]) -> None:
    runs = satellite(porta, monkeypatch, tmp_path, checks=checks)
    assert ask(porta, monkeypatch, f"publicar-satelite rdo {COMMIT}") == 0
    [run] = runs
    assert (run["only"], run["slugs"]) == ("1", ["rdo"])
    assert "--dry-run" not in run["cmd"]


def test_simular_satelite_nao_altera(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runs = satellite(porta, monkeypatch, tmp_path, live="b" * 40)
    assert ask(porta, monkeypatch, f"publicar-satelite rdo {COMMIT} simular") == 0
    assert runs[0]["cmd"][-1] == "--dry-run"


@pytest.mark.parametrize("change", [
    {"master": "b" * 40}, {"merged_by": "claudio-dev-sf[bot]"}, {"merge_sha": "b" * 40},
    {"checks": ("failure",)}, {"checks": ("success", None)},
])
def test_nao_publica_satelite_sem_aprovacao(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, change: dict[str, Any]) -> None:
    runs = satellite(porta, monkeypatch, tmp_path, **change)
    assert ask(porta, monkeypatch, f"publicar-satelite rdo {COMMIT}") == 3
    assert runs == []


def test_avisa_se_o_satelite_ficou_em_outro_commit(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    satellite(porta, monkeypatch, tmp_path, live="b" * 40)
    assert ask(porta, monkeypatch, f"publicar-satelite rdo {COMMIT}") == 4


def test_publicar_o_core_continua_sem_satelites(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runs = satellite(porta, monkeypatch, tmp_path)
    monkeypatch.setattr(porta, "recusa_da_master", lambda _: None)
    assert ask(porta, monkeypatch, f"publicar {COMMIT} simular") == 0
    assert (runs[0]["only"], runs[0]["slugs"]) == ("0", [])


def test_satelites_da_lista_existem_no_manifesto(porta: ModuleType) -> None:
    manifesto = json.loads((Path(__file__).parents[2] / "deploy/satellites.json").read_text(encoding="utf-8"))
    slugs = [s["slug"] for s in manifesto["satellites"]]
    assert all(slugs.count(nome) == 1 for nome in porta.SATELITES)


@pytest.mark.parametrize(("command", "steps"), [
    ("acertar-listas-2812 simular", ["simular"]), ("acertar-listas-2812", ["cópia", "aplicar"]),
])
def test_acerto_das_listas_copia_o_banco_antes(porta: ModuleType, monkeypatch: pytest.MonkeyPatch, command: str, steps: list[str]) -> None:
    done: list[str] = []
    monkeypatch.setattr(porta, "copiar_banco", lambda: done.append("cópia"))
    monkeypatch.setattr(porta, "na_api", lambda _program, mode: done.append(mode) or 0)
    assert ask(porta, monkeypatch, command) == 0
    assert done == steps
    compile(porta.ACERTO_DAS_LISTAS, "programa", "exec")
    assert ask(porta, monkeypatch, "acertar-listas-2812 agora") == 2
