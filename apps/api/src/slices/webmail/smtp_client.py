"""Cliente SMTP Pessoal com cifragem autenticada (100% stdlib Python)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from src.config import settings
from src.core.errors import AppException

_ENC_PREFIX = "encv1:"
_SMTP_TIMEOUT_SECONDS = 15.0


def _derive_smtp_keys() -> tuple[bytes, bytes]:
    secret = settings.SECRET_KEY.encode("utf-8")
    enc_key = hashlib.sha256(b"sf-webmail-smtp-enc-v1:" + secret).digest()
    mac_key = hashlib.sha256(b"sf-webmail-smtp-mac-v1:" + secret).digest()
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


def encrypt_smtp_password(plaintext: str) -> str:
    """Cifra senha SMTP usando SHA256-CTR + HMAC-SHA256 com domain separation."""
    enc_key, mac_key = _derive_smtp_keys()
    nonce = secrets.token_bytes(16)
    ciphertext = _sha256_ctr_xor(enc_key, nonce, plaintext.encode("utf-8"))
    tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_smtp_password(token: str | None) -> str | None:
    """Decifra senha SMTP previamente cifrada por `encrypt_smtp_password`."""
    if not token:
        return None
    raw_token = token.strip()
    if not raw_token:
        return None
    if not raw_token.startswith(_ENC_PREFIX):
        raise AppException(message="Credencial SMTP com formato inválido.", status_code=500)
    try:
        blob = base64.urlsafe_b64decode(raw_token[len(_ENC_PREFIX) :].encode("ascii"))
    except Exception as exc:
        raise AppException(message="Falha ao decodificar credencial SMTP.", status_code=500) from exc

    if len(blob) < 48:
        raise AppException(message="Credencial SMTP corrompida.", status_code=500)

    nonce = blob[:16]
    tag = blob[16:48]
    ciphertext = blob[48:]
    enc_key, mac_key = _derive_smtp_keys()
    expected_tag = hmac.new(mac_key, b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise AppException(message="Falha de integridade na credencial SMTP.", status_code=500)

    plaintext_bytes = _sha256_ctr_xor(enc_key, nonce, ciphertext)
    return plaintext_bytes.decode("utf-8")


def _open_smtp_sync(
    *,
    host: str,
    port: int,
    security: str,
    username: str,
    password: str,
) -> smtplib.SMTP:
    ssl_ctx = ssl.create_default_context()
    sec = (security or "starttls").strip().lower()
    if sec == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            host=host,
            port=port,
            timeout=_SMTP_TIMEOUT_SECONDS,
            context=ssl_ctx,
        )
    else:
        server = smtplib.SMTP(host=host, port=port, timeout=_SMTP_TIMEOUT_SECONDS)
        server.ehlo()
        if sec == "starttls":
            server.starttls(context=ssl_ctx)
            server.ehlo()
    if username.strip():
        server.login(username.strip(), password)
    return server


async def test_smtp_connection(
    *,
    host: str,
    port: int,
    security: str,
    username: str,
    password: str,
    from_email: str,
    from_name: str | None = None,
    send_test_email: bool = False,
) -> dict[str, str]:
    """Valida conexão/autenticação SMTP e opcionalmente envia e-mail de teste."""

    def _run() -> dict[str, str]:
        server = _open_smtp_sync(
            host=host,
            port=port,
            security=security,
            username=username,
            password=password,
        )
        try:
            if send_test_email:
                msg = EmailMessage()
                msg["From"] = formataddr((from_name or from_email, from_email))
                msg["To"] = from_email
                msg["Subject"] = "[SoftForge Webmail] Teste de conexão SMTP Pessoal"
                msg["Date"] = formatdate(localtime=True)
                domain = from_email.split("@", 1)[1] if "@" in from_email else "localhost"
                msg["Message-ID"] = make_msgid(domain=domain)
                msg.set_content(
                    "Conexão SMTP Pessoal autenticada com sucesso pelo SoftForge Webmail."
                )
                server.send_message(msg, from_addr=from_email, to_addrs=[from_email])
                return {"message": f"Conexão autenticada e e-mail de teste enviado para {from_email}."}
            return {"message": "Conexão SMTP autenticada com sucesso."}
        finally:
            try:
                server.quit()
            except Exception:
                pass

    try:
        return await asyncio.to_thread(_run)
    except AppException:
        raise
    except Exception as exc:
        raise AppException(
            message=f"Falha na conexão SMTP ({host}:{port}): {exc}",
            status_code=400,
            code="WEBMAIL_SMTP_TEST_FAILED",
        ) from exc


async def send_via_smtp(
    *,
    host: str,
    port: int,
    security: str,
    username: str,
    password: str,
    from_email: str,
    from_name: str | None,
    to_addrs: list[tuple[str | None, str]],
    cc_addrs: list[tuple[str | None, str]] | None = None,
    bcc_addrs: list[tuple[str | None, str]] | None = None,
    subject: str,
    text_body: str,
    html_body: str = "",
    in_reply_to: list[str] | None = None,
    references: list[str] | None = None,
    attachments: list[tuple[str, str, bytes]] | None = None,
) -> dict[str, str]:
    """Constrói mensagem RFC 5322 e envia pelo servidor SMTP pessoal."""
    cc_list = list(cc_addrs or [])
    bcc_list = list(bcc_addrs or [])
    all_rcpts = [email for _, email in [*to_addrs, *cc_list, *bcc_list] if email.strip()]
    if not all_rcpts:
        raise AppException(message="Informe ao menos um destinatário válido.", status_code=400)

    msg = EmailMessage()
    msg["From"] = formataddr((from_name or from_email, from_email))
    msg["To"] = ", ".join(formataddr((name or "", addr)) if name else addr for name, addr in to_addrs)
    if cc_list:
        msg["Cc"] = ", ".join(formataddr((name or "", addr)) if name else addr for name, addr in cc_list)
    msg["Subject"] = subject or "(Sem assunto)"
    msg["Date"] = formatdate(localtime=True)
    domain = from_email.split("@", 1)[1] if "@" in from_email else "localhost"
    message_id = make_msgid(domain=domain)
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = " ".join(in_reply_to)
    if references:
        msg["References"] = " ".join(references)

    msg.set_content(text_body or " ", charset="utf-8")
    if html_body and html_body.strip():
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

    for filename, content_type, data in attachments or []:
        maintype, _, subtype = (content_type or "application/octet-stream").partition("/")
        msg.add_attachment(
            data,
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=filename or "anexo",
        )

    def _run() -> dict[str, str]:
        server = _open_smtp_sync(
            host=host,
            port=port,
            security=security,
            username=username,
            password=password,
        )
        try:
            server.send_message(msg, from_addr=from_email, to_addrs=all_rcpts)
        finally:
            try:
                server.quit()
            except Exception:
                pass
        return {"email_id": message_id, "submission_id": message_id}

    try:
        return await asyncio.to_thread(_run)
    except AppException:
        raise
    except Exception as exc:
        raise AppException(
            message=f"Falha ao enviar mensagem via SMTP Pessoal: {exc}",
            status_code=502,
            code="WEBMAIL_SMTP_SEND_FAILED",
        ) from exc
