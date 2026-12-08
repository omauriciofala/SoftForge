"""Cifragem autenticada de credenciais e assinatura de state OAuth para o ToolBox (100% stdlib)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from src.config import settings
from src.core.errors import AppException

_ENC_PREFIX = "encv1:"
_STATE_PREFIX = "st1."


def _derive_keys() -> tuple[bytes, bytes]:
    secret = settings.SECRET_KEY.encode("utf-8")
    enc_key = hashlib.sha256(b"sf-toolbox-cred-enc-v1:" + secret).digest()
    mac_key = hashlib.sha256(b"sf-toolbox-cred-mac-v1:" + secret).digest()
    return enc_key, mac_key


def _derive_state_key() -> bytes:
    secret = settings.SECRET_KEY.encode("utf-8")
    return hashlib.sha256(b"sf-toolbox-oauth-state-v1:" + secret).digest()


def _sha256_ctr_xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    out = bytearray(len(data))
    counter = 0
    offset = 0
    while offset < len(data):
        block_key = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        chunk = data[offset : offset + 32]
        for idx, byte in enumerate(chunk):
            out[offset + idx] = byte ^ block_key[idx]
        offset += 32
        counter += 1
    return bytes(out)


def encrypt_secret(plaintext: str) -> str:
    """Cifra texto sensível usando SHA256-CTR + HMAC-SHA256 com domain separation."""
    enc_key, mac_key = _derive_keys()
    nonce = secrets.token_bytes(16)
    ciphertext = _sha256_ctr_xor(enc_key, nonce, plaintext.encode("utf-8"))
    tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_secret(token: str | None) -> str | None:
    """Decifra segredo previamente cifrado por `encrypt_secret`."""
    if not token:
        return None
    raw_token = token.strip()
    if not raw_token:
        return None
    if not raw_token.startswith(_ENC_PREFIX):
        raise AppException(message="Credencial do ToolBox com formato inválido.", status_code=500)
    try:
        blob = base64.urlsafe_b64decode(raw_token[len(_ENC_PREFIX) :].encode("ascii"))
    except Exception as exc:
        raise AppException(message="Falha ao decodificar credencial do ToolBox.", status_code=500) from exc

    if len(blob) < 48:
        raise AppException(message="Credencial do ToolBox corrompida.", status_code=500)

    nonce = blob[:16]
    tag = blob[16:48]
    ciphertext = blob[48:]
    enc_key, mac_key = _derive_keys()
    expected_tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise AppException(message="Falha de integridade na credencial do ToolBox.", status_code=500)

    plaintext_bytes = _sha256_ctr_xor(enc_key, nonce, ciphertext)
    try:
        return plaintext_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AppException(message="Falha ao decodificar conteúdo da credencial.", status_code=500) from exc


def encrypt_json(payload: dict[str, Any]) -> str:
    """Serializa e cifra um dicionário JSON."""
    serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return encrypt_secret(serialized)


def decrypt_json(token: str | None) -> dict[str, Any]:
    """Decifra e desserializa um dicionário JSON."""
    plaintext = decrypt_secret(token)
    if not plaintext:
        return {}
    try:
        loaded = json.loads(plaintext)
    except json.JSONDecodeError as exc:
        raise AppException(message="Credencial JSON do ToolBox inválida.", status_code=500) from exc
    if not isinstance(loaded, dict):
        raise AppException(message="Credencial JSON do ToolBox com estrutura inválida.", status_code=500)
    return loaded


def sign_oauth_state(payload: dict[str, Any], ttl_seconds: int = 600) -> str:
    """Assina state OAuth com HMAC-SHA256 e expiração (TTL padrão 10 min)."""
    now = int(time.time())
    body = {
        **payload,
        "iat": now,
        "exp": now + max(60, int(ttl_seconds)),
        "nonce": secrets.token_urlsafe(12),
    }
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_derive_state_key(), b64_body.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{_STATE_PREFIX}{b64_body}.{b64_sig}"


def verify_oauth_state(state: str | None) -> dict[str, Any]:
    """Valida assinatura HMAC-SHA256 e expiração de um state OAuth."""
    if not state or not state.startswith(_STATE_PREFIX):
        raise AppException(
            message="Parâmetro state OAuth ausente ou inválido.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_INVALID",
        )
    rest = state[len(_STATE_PREFIX) :]
    if "." not in rest:
        raise AppException(
            message="Parâmetro state OAuth malformado.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_INVALID",
        )
    b64_body, b64_sig = rest.split(".", 1)
    expected_sig = hmac.new(_derive_state_key(), b64_body.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(b64_sig, expected_b64):
        raise AppException(
            message="Assinatura do state OAuth inválida ou adulterada.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_TAMPERED",
        )

    padded = b64_body + "=" * (-len(b64_body) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise AppException(
            message="Conteúdo do state OAuth inválido.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_INVALID",
        ) from exc
    if not isinstance(decoded, dict):
        raise AppException(
            message="Payload do state OAuth inválido.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_INVALID",
        )
    exp = int(decoded.get("exp") or 0)
    if exp < int(time.time()):
        raise AppException(
            message="Sessão de autorização Google expirada. Tente conectar novamente.",
            status_code=400,
            code="TOOLBOX_OAUTH_STATE_EXPIRED",
        )
    return decoded
