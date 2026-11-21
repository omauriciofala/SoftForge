"""Cifragem autenticada em repouso (`encv1:`) para chaves de API de Provedores de IA (100% stdlib Python)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from src.config import settings
from src.core.errors import AppException

_ENC_PREFIX = "encv1:"


def _derive_ai_provider_keys() -> tuple[bytes, bytes]:
    secret = settings.SECRET_KEY.encode("utf-8")
    enc_key = hashlib.sha256(b"sf-ai-providers-enc-v1:" + secret).digest()
    mac_key = hashlib.sha256(b"sf-ai-providers-mac-v1:" + secret).digest()
    return enc_key, mac_key


def _sha256_ctr_xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    out = bytearray(len(data))
    counter = 0
    offset = 0
    while offset < len(data):
        block_key = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        chunk = data[offset : offset + 32]
        for idx, b in enumerate(chunk):
            out[offset + idx] = b ^ block_key[idx]
        offset += 32
        counter += 1
    return bytes(out)


def encrypt_api_key(plaintext: str) -> str:
    """Cifra chave de API usando SHA256-CTR + HMAC-SHA256 com domain separation."""
    clean = plaintext.strip()
    if not clean:
        raise AppException(message="Chave de API não pode ser vazia.", status_code=400)
    enc_key, mac_key = _derive_ai_provider_keys()
    nonce = secrets.token_bytes(16)
    ciphertext = _sha256_ctr_xor(enc_key, nonce, clean.encode("utf-8"))
    tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_api_key(token: str | None) -> str | None:
    """Decifra chave de API previamente cifrada por `encrypt_api_key`."""
    if not token:
        return None
    raw_token = token.strip()
    if not raw_token:
        return None
    if not raw_token.startswith(_ENC_PREFIX):
        raise AppException(
            message="Credencial de provedor de IA com formato inválido.",
            status_code=500,
            code="AI_PROVIDER_KEY_INVALID_FORMAT",
        )
    try:
        blob = base64.urlsafe_b64decode(raw_token[len(_ENC_PREFIX) :].encode("ascii"))
    except Exception as exc:
        raise AppException(
            message="Falha ao decodificar credencial de provedor de IA.",
            status_code=500,
            code="AI_PROVIDER_KEY_DECODE_FAILED",
        ) from exc

    if len(blob) < 48:
        raise AppException(
            message="Credencial de provedor de IA corrompida.",
            status_code=500,
            code="AI_PROVIDER_KEY_CORRUPTED",
        )

    nonce = blob[:16]
    tag = blob[16:48]
    ciphertext = blob[48:]
    enc_key, mac_key = _derive_ai_provider_keys()
    expected_tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise AppException(
            message="Falha de integridade na credencial de provedor de IA.",
            status_code=500,
            code="AI_PROVIDER_KEY_INTEGRITY_FAILED",
        )

    plaintext_bytes = _sha256_ctr_xor(enc_key, nonce, ciphertext)
    return plaintext_bytes.decode("utf-8")


def extract_last4(raw_key: str | None) -> str | None:
    """Retorna os 4 últimos caracteres da chave para exibição mascarada segura."""
    if not raw_key:
        return None
    clean = raw_key.strip()
    if not clean:
        return None
    return clean[-4:] if len(clean) >= 4 else clean


def mask_api_key(raw_key: str | None = None, last4: str | None = None) -> str:
    """Mascara a chave sem expor o segredo completo."""
    if raw_key:
        clean = raw_key.strip()
        if len(clean) <= 8:
            return "••••••••"
        return f"{clean[:4]}••••••••{clean[-4:]}"
    if last4:
        return f"••••{last4.strip()}"
    return ""
