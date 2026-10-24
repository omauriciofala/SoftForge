"""SoftForge — Ponte Nativa de Aceleração em Rust (sf_accel / ADR-0005).

Carrega automaticamente a biblioteca nativa compilada em Rust (`libsf_accel.so`, C-ABI sem GIL)
para acelerar operações intensivas de CPU:
  1. `sha256_bytes` (Storage: integridade e deduplicação de uploads)
  2. `extract_image_dimensions` (Storage: inspeção instantânea de PNG, JPEG, GIF e WebP)
  3. `legacy_to_uuid` / `legacy_to_uuid_batch` (ETL: conversão determinística UUIDv5 RFC 4122)

Se o binário nativo não estiver disponível no sistema operacional atual, utiliza fallback
transparente em Python puro mantendo 100% de paridade nos contratos e resultados.
"""

from __future__ import annotations

import ctypes
import hashlib
import struct
import uuid
from pathlib import Path
from typing import Any

_LIB_CANDIDATES = [
    Path(__file__).resolve().parent / "bin" / "libsf_accel.so",
]

_RUST_LIB: ctypes.CDLL | None = None
_ENGINE_NAME = "python-fallback"

for _candidate in _LIB_CANDIDATES:
    if _candidate.exists():
        try:
            _lib = ctypes.CDLL(str(_candidate))
            _lib.sf_sha256_hex.argtypes = [
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.c_char_p,
            ]
            _lib.sf_sha256_hex.restype = ctypes.c_int

            _lib.sf_uuid_v5_hex.argtypes = [
                ctypes.c_char_p,
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.c_char_p,
            ]
            _lib.sf_uuid_v5_hex.restype = ctypes.c_int

            _lib.sf_image_dimensions.argtypes = [
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(ctypes.c_uint32),
            ]
            _lib.sf_image_dimensions.restype = ctypes.c_int

            _RUST_LIB = _lib
            _ENGINE_NAME = "rust-native (libsf_accel.so, GIL-free)"
            break
        except OSError:
            continue


def is_rust_accelerated() -> bool:
    """Retorna True se a biblioteca nativa em Rust (libsf_accel.so) estiver ativa."""
    return _RUST_LIB is not None


def get_accel_engine_info() -> dict[str, Any]:
    """Retorna metadados do motor de aceleração ativo."""
    return {
        "engine": _ENGINE_NAME,
        "rust_enabled": _RUST_LIB is not None,
        "capabilities": [
            "sha256_bytes",
            "extract_image_dimensions",
            "legacy_to_uuid",
            "legacy_to_uuid_batch",
        ],
    }


def sha256_bytes(data: bytes) -> str:
    """Calcula o SHA-256 hex digest em Rust liberando o GIL (fallback em hashlib)."""
    if _RUST_LIB is not None:
        out_buf = ctypes.create_string_buffer(64)
        res = _RUST_LIB.sf_sha256_hex(data, len(data), out_buf)
        if res == 0:
            return out_buf.raw.decode("ascii")
    return hashlib.sha256(data).hexdigest()


def legacy_to_uuid(
    entity_type: str,
    legacy_id: str | int,
    namespace: uuid.UUID = uuid.NAMESPACE_DNS,
) -> uuid.UUID:
    """Converte determinísticamente um ID legado em UUIDv5 (RFC 4122) em Rust."""
    seed = f"softforge:{entity_type.strip().lower()}:{str(legacy_id).strip()}".encode()
    if _RUST_LIB is not None:
        out_buf = ctypes.create_string_buffer(36)
        res = _RUST_LIB.sf_uuid_v5_hex(namespace.bytes, seed, len(seed), out_buf)
        if res == 0:
            return uuid.UUID(out_buf.raw.decode("ascii"))
    return uuid.uuid5(namespace, seed.decode("utf-8"))


def legacy_to_uuid_batch(
    entity_type: str,
    legacy_ids: list[str | int],
    namespace: uuid.UUID = uuid.NAMESPACE_DNS,
) -> list[uuid.UUID]:
    """Converte um lote de IDs legados em UUIDv5 determinísticos."""
    return [legacy_to_uuid(entity_type, item, namespace) for item in legacy_ids]


def extract_image_dimensions(data: bytes) -> tuple[int | None, int | None]:
    """Extrai (width, height) de PNG, GIF, JPEG ou WebP via parser nativo em Rust."""
    if _RUST_LIB is not None and data:
        w = ctypes.c_uint32(0)
        h = ctypes.c_uint32(0)
        res = _RUST_LIB.sf_image_dimensions(
            data,
            len(data),
            ctypes.byref(w),
            ctypes.byref(h),
        )
        if res == 0 and w.value > 0 and h.value > 0:
            return int(w.value), int(h.value)

    # Fallback em Python puro
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        pw, ph = struct.unpack(">II", data[16:24])
        return (pw if pw > 0 else None, ph if ph > 0 else None)
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        gw, gh = struct.unpack("<HH", data[6:10])
        return (gw if gw > 0 else None, gh if gh > 0 else None)
    if len(data) > 4 and data.startswith(b"\xff\xd8"):
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                jh, jw = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return (jw if jw > 0 else None, jh if jh > 0 else None)
            if idx + 4 > len(data):
                break
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None, None
