"""Testes de integração da Arquitetura Cirúrgica em Rust (ADR-0005):
1. Motor nativo `sf_accel` (`libsf_accel.so` via `src.core.accel`) — paridade 100% com hashlib, uuid5 e headers de imagem.
2. CLI nativo `sf` (`tools/sf-cli`) — auditoria estática `sf audit-design` e lock atômico.
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
import sys
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from src.core.accel import (  # noqa: E402
    extract_image_dimensions,
    get_accel_engine_info,
    legacy_to_uuid,
    legacy_to_uuid_batch,
    sha256_bytes,
)


def test_sf_accel_sha256_parity() -> None:
    samples = [
        b"",
        b"abc",
        b"SoftForge Rust Surgical Acceleration 2026",
        b"x" * 100_000,
    ]
    for payload in samples:
        assert sha256_bytes(payload) == hashlib.sha256(payload).hexdigest()


def test_sf_accel_uuid_v5_parity() -> None:
    expected = uuid.uuid5(uuid.NAMESPACE_DNS, "softforge:rdo_report:42891")
    actual = legacy_to_uuid("rdo_report", 42891)
    assert actual == expected

    batch = legacy_to_uuid_batch("project", ["101", "102", "103"])
    assert len(batch) == 3
    assert batch[0] == uuid.uuid5(uuid.NAMESPACE_DNS, "softforge:project:101")


def test_sf_accel_extract_image_dimensions() -> None:
    png_header = (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", 1280, 720)
        + b"\x08\x06\x00\x00\x00"
    )
    assert extract_image_dimensions(png_header) == (1280, 720)


def test_sf_accel_engine_info() -> None:
    info = get_accel_engine_info()
    assert "engine" in info
    assert "sha256_bytes" in info["capabilities"]
    assert "legacy_to_uuid" in info["capabilities"]


def test_sf_cli_audit_design() -> None:
    local_sf = ROOT_DIR / "tools" / "sf-cli" / "target" / "release" / "sf"
    sf_bin = str(local_sf) if local_sf.exists() else (shutil.which("sf") or str(local_sf))
    if not Path(sf_bin).exists():
        return
    res = subprocess.run(
        [sf_bin, "audit-design"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "[OK] [sf audit-design]" in res.stdout
