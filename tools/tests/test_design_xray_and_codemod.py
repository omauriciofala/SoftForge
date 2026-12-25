"""Testes automatizados do scanner Raio-X AST e codemod de substituição (ADR-0024 Fase 2)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNER_SCRIPT = REPO_ROOT / "tools" / "scripts" / "design_xray_scanner.mjs"
CODEMOD_SCRIPT = REPO_ROOT / "tools" / "scripts" / "design_codemod_swap.mjs"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Binário node ausente no container Python efêmero; validado no host.",
)


def _make_mini_repo(tmp_path: Path) -> Path:
    ui_dir = tmp_path / "apps" / "web" / "src" / "components" / "ui"
    feat_dir = tmp_path / "apps" / "web" / "src" / "features" / "demo"
    ui_dir.mkdir(parents=True)
    feat_dir.mkdir(parents=True)

    button_src = "export const Button = (props: any) => <button {...props} />;\n"
    clearable_src = "export const ClearableInput = (props: any) => <input {...props} />;\n"
    select_src = "export const SearchableSelect = (props: any) => <div {...props} />;\n"

    (ui_dir / "button.tsx").write_text(button_src, encoding="utf-8")
    (ui_dir / "clearable-input.tsx").write_text(clearable_src, encoding="utf-8")
    (ui_dir / "searchable-select.tsx").write_text(select_src, encoding="utf-8")

    registry = {
        "schemaVersion": "1.0.0",
        "designSystem": "sf-design",
        "components": [
            {
                "name": "Button",
                "file": "src/components/ui/button.tsx",
                "importPath": "@/components/ui/button",
                "category": "acoes",
                "version": "1.0.0",
                "sha256": hashlib.sha256(button_src.encode()).hexdigest(),
                "enforced": True,
                "replacesHtmlTags": ["button"],
                "editableProps": {},
                "presets": [],
            },
            {
                "name": "ClearableInput",
                "file": "src/components/ui/clearable-input.tsx",
                "importPath": "@/components/ui/clearable-input",
                "category": "formularios",
                "version": "1.0.0",
                "sha256": hashlib.sha256(clearable_src.encode()).hexdigest(),
                "enforced": True,
                "replacesHtmlTags": ["input"],
                "editableProps": {},
                "presets": [],
            },
            {
                "name": "SearchableSelect",
                "file": "src/components/ui/searchable-select.tsx",
                "importPath": "@/components/ui/searchable-select",
                "category": "formularios",
                "version": "1.0.0",
                "sha256": hashlib.sha256(select_src.encode()).hexdigest(),
                "enforced": True,
                "replacesHtmlTags": ["select"],
                "editableProps": {},
                "presets": [],
            },
        ],
        "compositeBlocks": [],
        "regressionBaselines": {
            "maxLegacyDirect": {
                "button": 0,
                "input": 0,
                "select": 0,
                "table": 0,
            }
        },
    }
    (ui_dir / "registry.json").write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return tmp_path


def test_xray_scanner_detects_legacy_tags_and_design_violations(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)
    demo_tsx = repo / "apps" / "web" / "src" / "features" / "demo" / "DemoView.tsx"
    demo_tsx.write_text(
        """import React, { useState } from "react";
import { Button } from "@/components/ui/button";

export function DemoView() {
  const [name, setName] = useState("");
  const [status, setStatus] = useState("a");
  return (
    <div>
      <Button>OK</Button>
      <label>Login / E-mail</label>
      <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nome" />
      <select value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="a">Ativo</option>
        <option value="b">Inativo</option>
      </select>
      <table>
        <thead><tr><th>#</th><th>Item</th></tr></thead>
      </table>
      <button type="button">Salvar Alterações</button>
    </div>
  );
}
""",
        encoding="utf-8",
    )

    res = subprocess.run(
        ["node", str(SCANNER_SCRIPT), "--repo-root", str(repo), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    report = json.loads(res.stdout)
    assert report["ok"] is True
    assert report["scannedFiles"] == 1
    assert report["summary"]["canonicalCount"] == 1

    tags = {item["tag"]: item for item in report["legacyItems"]}
    assert tags["input"]["classification"] == "direto"
    assert tags["select"]["classification"] == "direto"
    assert tags["button"]["classification"] == "direto"
    assert tags["table"]["classification"] == "complexo"

    rules = {v["rule"] for v in report["violations"]}
    assert "slash_synonym" in rules
    assert "decorative_hash_column" in rules
    assert "verbose_save_button" in rules

    # --check-registry deve falhar pois maxLegacyDirect está zerado na fixture
    reg_res = subprocess.run(
        ["node", str(SCANNER_SCRIPT), "--repo-root", str(repo), "--check-registry"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert reg_res.returncode == 1
    assert "regressions" in reg_res.stderr


def test_codemod_swap_replaces_direct_tags_and_blocks_complex_checkbox(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)
    demo_tsx = repo / "apps" / "web" / "src" / "features" / "demo" / "SwapFixture.tsx"
    demo_tsx.write_text(
        """import React, { useState } from "react";

export function SwapFixture() {
  const [q, setQ] = useState("");
  const [st, setSt] = useState("open");
  const [chk, setChk] = useState(false);
  return (
    <div>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar" />
      <select value={st} onChange={(e) => setSt(e.target.value)}>
        <option value="open">Aberta</option>
        <option value="closed">Fechada</option>
      </select>
      <button type="button">Aplicar</button>
      <input type="checkbox" checked={chk} onChange={(e) => setChk(e.target.checked)} />
    </div>
  );
}
""",
        encoding="utf-8",
    )

    # 1. Troca direta de <input>, <select> e <button> com injeção automática de imports
    payload = {
        "repoRoot": str(repo),
        "dryRun": False,
        "items": [
            {"loc": "src/features/demo/SwapFixture.tsx:9:6", "targetComponent": "ClearableInput"},
            {"loc": "src/features/demo/SwapFixture.tsx:10:6", "targetComponent": "SearchableSelect"},
            {"loc": "src/features/demo/SwapFixture.tsx:14:6", "targetComponent": "Button"},
        ],
    }
    res = subprocess.run(
        ["node", str(CODEMOD_SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    out = json.loads(res.stdout)
    assert out["ok"] is True
    assert out["swappedCount"] == 3

    updated = demo_tsx.read_text(encoding="utf-8")
    assert 'import { ClearableInput } from "@/components/ui/clearable-input";' in updated
    assert 'import { SearchableSelect } from "@/components/ui/searchable-select";' in updated
    assert 'import { Button } from "@/components/ui/button";' in updated
    assert "<ClearableInput value={q}" in updated
    assert "<SearchableSelect options=" in updated
    assert "onChange={(val) => setSt(val)}" in updated
    assert '<Button type="button">Aplicar</Button>' in updated

    # 2. Rejeição determinística de checkbox como troca complexa (requer DevTask)
    complex_payload = {
        "repoRoot": str(repo),
        "dryRun": True,
        "items": [
            {"loc": "src/features/demo/SwapFixture.tsx:15:6", "targetComponent": "ClearableInput"},
        ],
    }
    res_complex = subprocess.run(
        ["node", str(CODEMOD_SCRIPT)],
        input=json.dumps(complex_payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_complex.returncode == 1
    out_complex = json.loads(res_complex.stdout)
    assert out_complex["ok"] is False
    assert "COMPLEX_SWAP_REQUIRES_DEVTASK" in out_complex["error"]
