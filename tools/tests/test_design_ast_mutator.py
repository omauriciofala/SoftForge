"""Testes automatizados do mutador AST cirúrgico (`tools/scripts/design_ast_mutator.mjs`)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MUTATOR_SCRIPT = REPO_ROOT / "tools" / "scripts" / "design_ast_mutator.mjs"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Binário node ausente no container Python efêmero; validado no host.",
)


def _run_mutator(payload: dict) -> tuple[int, dict]:
    proc = subprocess.run(
        ["node", str(MUTATOR_SCRIPT)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    out = proc.stdout.strip() or proc.stderr.strip()
    return proc.returncode, json.loads(out)


def _write_sample(tmp_path: Path, content: str, rel: str = "src/features/demo/DemoView.tsx") -> Path:
    file_path = tmp_path / "apps" / "web" / rel
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return file_path


def test_mutator_edits_static_text_preserving_formatting(tmp_path: Path) -> None:
    sample = (
        "// Comentário preservado\n"
        "export function DemoView() {\n"
        "  return (\n"
        "    <div>\n"
        "      <h1>Painel Antigo</h1>\n"
        "    </div>\n"
        "  );\n"
        "}\n"
    )
    target = _write_sample(tmp_path, sample)

    code, res = _run_mutator(
        {
            "repoRoot": str(tmp_path),
            "dryRun": False,
            "mutations": [
                {
                    "loc": "src/features/demo/DemoView.tsx:5:6",
                    "kind": "text",
                    "expectedOriginal": "Painel Antigo",
                    "newValue": "Painel Novo",
                }
            ],
        }
    )
    assert code == 0, res
    assert res["ok"] is True
    updated = target.read_text(encoding="utf-8")
    assert "// Comentário preservado\n" in updated
    assert "      <h1>Painel Novo</h1>\n" in updated


def test_mutator_rejects_dynamic_expression(tmp_path: Path) -> None:
    sample = (
        "export function DemoView({ user }: { user: { name: string } }) {\n"
        "  return <span>{user.name}</span>;\n"
        "}\n"
    )
    _write_sample(tmp_path, sample)

    code, res = _run_mutator(
        {
            "repoRoot": str(tmp_path),
            "dryRun": False,
            "mutations": [
                {
                    "loc": "src/features/demo/DemoView.tsx:2:9",
                    "kind": "text",
                    "newValue": "Texto Estático",
                }
            ],
        }
    )
    assert code != 0
    assert res["ok"] is False
    assert "dinâm" in str(res.get("error", "")).lower() or "DYNAMIC" in str(res.get("error", ""))


def test_mutator_edits_props_and_grid_span_and_supports_dry_run(tmp_path: Path) -> None:
    sample = (
        "export function DemoView() {\n"
        "  return (\n"
        '    <div className="grid grid-cols-12">\n'
        '      <Input className="col-span-6" placeholder="Buscar..." />\n'
        '      <Button variant="outline">Enviar</Button>\n'
        "    </div>\n"
        "  );\n"
        "}\n"
    )
    target = _write_sample(tmp_path, sample)

    # 1. Dry-run gera diff sem modificar o disco
    code_dry, res_dry = _run_mutator(
        {
            "repoRoot": str(tmp_path),
            "dryRun": True,
            "mutations": [
                {
                    "loc": "src/features/demo/DemoView.tsx:4:6",
                    "kind": "prop",
                    "propName": "placeholder",
                    "newValue": "Filtrar clientes...",
                },
                {
                    "loc": "src/features/demo/DemoView.tsx:4:6",
                    "kind": "grid_span",
                    "newValue": "col-span-12",
                },
                {
                    "loc": "src/features/demo/DemoView.tsx:5:6",
                    "kind": "prop",
                    "propName": "variant",
                    "newValue": "default",
                },
            ],
        }
    )
    assert code_dry == 0, res_dry
    assert res_dry["ok"] is True
    assert "Filtrar clientes..." in res_dry["diff"]
    assert "col-span-12" in res_dry["diff"]
    assert target.read_text(encoding="utf-8") == sample

    # 2. Execução real aplica todas as mutações no mesmo arquivo
    code_apply, res_apply = _run_mutator(
        {
            "repoRoot": str(tmp_path),
            "dryRun": False,
            "mutations": [
                {
                    "loc": "src/features/demo/DemoView.tsx:4:6",
                    "kind": "prop",
                    "propName": "placeholder",
                    "newValue": "Filtrar clientes...",
                },
                {
                    "loc": "src/features/demo/DemoView.tsx:4:6",
                    "kind": "grid_span",
                    "newValue": "col-span-12",
                },
                {
                    "loc": "src/features/demo/DemoView.tsx:5:6",
                    "kind": "prop",
                    "propName": "variant",
                    "newValue": "default",
                },
            ],
        }
    )
    assert code_apply == 0, res_apply
    assert res_apply["ok"] is True
    final_src = target.read_text(encoding="utf-8")
    assert 'placeholder="Filtrar clientes..."' in final_src
    assert 'className="col-span-12"' in final_src
    assert 'variant="default"' in final_src


def test_mutator_blocks_path_traversal(tmp_path: Path) -> None:
    code, res = _run_mutator(
        {
            "repoRoot": str(tmp_path),
            "dryRun": True,
            "mutations": [
                {
                    "loc": "../../etc/passwd:1:0",
                    "kind": "text",
                    "newValue": "nope",
                }
            ],
        }
    )
    assert code != 0
    assert res["ok"] is False
