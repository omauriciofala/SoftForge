"""Cliente JMAP + Management API para o Stalwart Mail Server v1.1.1 e sanitizador HTML anti-XSS."""

from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import urllib.parse
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from typing import Any

import httpx

from src.config import settings
from src.core.errors import AppException, NotFoundException

MANAGED_FORWARD_SCRIPT_NAME = "sf_auto_forward"
_SIEVE_META_PREFIX = "# sf-forwarding-v1:"
_EMAIL_ADDR_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def _parse_retry_after_seconds(resp: httpx.Response) -> int | None:
    raw = (resp.headers.get("Retry-After") or "").strip()
    if raw.isdigit():
        return max(1, int(raw))
    return None


def _normalize_forward_targets(raw_targets: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for item in raw_targets:
        addr = item.strip().lower()
        if not addr:
            continue
        if any(ch in addr for ch in ('"', "\\", "\r", "\n", ";")) or not _EMAIL_ADDR_RE.match(addr):
            raise AppException(
                message=f"Endereço de encaminhamento inválido: '{item}'.",
                status_code=400,
                code="INVALID_FORWARD_ADDRESS",
            )
        if addr not in seen:
            seen.add(addr)
            clean.append(addr)
    return clean


def _normalize_allowlist_senders(raw_senders: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for item in raw_senders:
        addr = str(item or "").strip().lower()
        if not addr or any(ch in addr for ch in ('"', "\\", "\r", "\n", ";", " ")):
            continue
        if not _EMAIL_ADDR_RE.match(addr):
            continue
        if addr not in seen:
            seen.add(addr)
            clean.append(addr)
    return clean


def build_managed_sieve_script(
    forward_to: list[str],
    *,
    keep_copy: bool = True,
    skip_spam: bool = True,
    allowlist_senders: list[str] | None = None,
    forwarding_enabled: bool = True,
) -> str:
    """Gera script Sieve combinado: encaminhamento + allowlist de remetentes não-spam."""
    targets = _normalize_forward_targets(forward_to)
    allowlist = _normalize_allowlist_senders(list(allowlist_senders or []))
    if not targets and not allowlist:
        raise AppException(
            message="Informe ao menos um e-mail válido para encaminhamento.",
            status_code=400,
            code="EMPTY_FORWARD_TARGETS",
        )
    meta_dict: dict[str, Any] = {
        "forward_to": targets,
        "keep_copy": bool(keep_copy),
        "skip_spam": bool(skip_spam),
    }
    if allowlist:
        meta_dict["allowlist"] = allowlist
    if not forwarding_enabled:
        meta_dict["forwarding_enabled"] = False
    meta = json.dumps(meta_dict, separators=(",", ":"))
    caps: list[str] = ['"mailbox"']
    if targets and keep_copy and forwarding_enabled:
        caps.insert(0, '"copy"')
    if allowlist:
        caps.extend(['"fileinto"', '"imap4flags"'])
    lines = [
        f"{_SIEVE_META_PREFIX} {meta}",
        f"require [{', '.join(caps)}];",
    ]
    if allowlist:
        addresses = ", ".join(f'"{addr}"' for addr in allowlist)
        lines.extend(
            [
                f'if address :is "from" [{addresses}] {{',
                '    addflag "$notjunk";',
                '    removeflag "$junk";',
                '    fileinto "INBOX";',
                "}",
            ]
        )
    if targets and forwarding_enabled:
        redirects = "\n".join(
            f'    redirect :copy "{addr}";' if keep_copy else f'    redirect "{addr}";'
            for addr in targets
        )
        if skip_spam:
            lines.extend(
                [
                    "if not anyof (",
                    '    header :contains "X-Spam-Status" "Yes",',
                    '    header :is "X-Spam-Flag" "YES"',
                    ") {",
                    redirects,
                    "}",
                ]
            )
        else:
            lines.append("\n".join(line.lstrip() for line in redirects.splitlines()))
    return "\n".join(lines) + "\n"


def build_forwarding_sieve_script(
    forward_to: list[str],
    *,
    keep_copy: bool = True,
    skip_spam: bool = True,
) -> str:
    """Compatibilidade: gera script de encaminhamento sem allowlist."""
    return build_managed_sieve_script(
        forward_to, keep_copy=keep_copy, skip_spam=skip_spam, allowlist_senders=None
    )


def parse_forwarding_sieve_script(script_text: str) -> dict[str, Any]:
    """Lê metadados e destinos de encaminhamento de um script Sieve salvo no Stalwart."""
    for line in script_text.splitlines()[:5]:
        stripped = line.strip()
        if stripped.startswith(_SIEVE_META_PREFIX):
            raw_json = stripped[len(_SIEVE_META_PREFIX) :].strip()
            try:
                parsed = json.loads(raw_json)
                if isinstance(parsed, dict):
                    return {
                        "forward_to": [
                            str(a).strip().lower()
                            for a in (parsed.get("forward_to") or [])
                            if str(a).strip()
                        ],
                        "keep_copy": bool(parsed.get("keep_copy", True)),
                        "skip_spam": bool(parsed.get("skip_spam", True)),
                        "allowlist": _normalize_allowlist_senders(
                            list(parsed.get("allowlist") or [])
                        ),
                        "forwarding_enabled": bool(parsed.get("forwarding_enabled", True)),
                    }
            except json.JSONDecodeError:
                pass
    matches = re.findall(r'redirect\s+(:copy\s+)?"([^"]+)"', script_text)
    targets = [addr.strip().lower() for _, addr in matches if addr.strip()]
    has_copy = any(bool(copy_flag.strip()) for copy_flag, _ in matches) if matches else True
    has_spam_guard = "X-Spam-Status" in script_text or "X-Spam-Flag" in script_text
    return {
        "forward_to": list(dict.fromkeys(targets)),
        "keep_copy": has_copy,
        "skip_spam": has_spam_guard,
        "allowlist": [],
        "forwarding_enabled": True,
    }

_STRIPPED_TAGS = {"script", "iframe", "object", "embed", "form", "meta", "link", "base", "applet"}
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_URL_ATTRS = {"href", "src", "poster", "xlink:href"}


def _is_safe_url(value: str, attr_name: str) -> bool:
    cleaned = "".join(ch for ch in value if ord(ch) >= 32).strip()
    lower = cleaned.lower()
    if not lower:
        return True
    if lower.startswith(("#", "/")):
        return True
    if lower.startswith(("http://", "https://", "mailto:", "tel:", "cid:")):
        return True
    if attr_name == "src" and lower.startswith("data:image/"):
        return not lower.startswith("data:image/svg+xml")
    return False


class _SafeEmailHtmlParser(HTMLParser):
    """Sanitizador estrito de HTML de e-mails baseado na stdlib `html.parser`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._chunks: list[str] = []
        self._skip_depth = 0
        self._in_style = False
        self._style_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low_tag = tag.lower()
        if low_tag in _STRIPPED_TAGS:
            if low_tag not in _VOID_TAGS:
                self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if low_tag == "style":
            self._in_style = True
            self._style_buf.clear()
            return

        safe_attrs: list[str] = []
        has_rel = False
        has_target = False
        for k, v in attrs:
            low_k = k.lower().strip()
            if not low_k or low_k.startswith("on") or low_k in {"srcdoc", "formaction"}:
                continue
            val = v or ""
            if low_k in _URL_ATTRS and not _is_safe_url(val, low_k):
                continue
            if low_k == "style":
                lower_val = val.lower()
                if any(bad in lower_val for bad in ("javascript:", "vbscript:", "expression(", "-moz-binding", "@import")):
                    continue
            if low_tag == "a" and low_k == "rel":
                has_rel = True
                val = "noopener noreferrer"
            if low_tag == "a" and low_k == "target":
                has_target = True
                val = "_blank"
            safe_attrs.append(f'{low_k}="{html.escape(val, quote=True)}"')

        if low_tag == "a":
            if not has_target:
                safe_attrs.append('target="_blank"')
            if not has_rel:
                safe_attrs.append('rel="noopener noreferrer"')

        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        self._chunks.append(f"<{low_tag}{attr_str}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low_tag = tag.lower()
        if low_tag in _STRIPPED_TAGS or self._skip_depth > 0:
            return
        self.handle_starttag(tag, attrs)
        if low_tag not in _VOID_TAGS:
            self._chunks.append(f"</{low_tag}>")

    def handle_endtag(self, tag: str) -> None:
        low_tag = tag.lower()
        if low_tag in _STRIPPED_TAGS:
            if low_tag not in _VOID_TAGS and self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if low_tag == "style":
            self._in_style = False
            css = "".join(self._style_buf)
            css = re.sub(r"@import[^;]+;?", "", css, flags=re.IGNORECASE)
            css = re.sub(r"expression\s*\([^)]*\)", "", css, flags=re.IGNORECASE)
            css = re.sub(r"javascript\s*:", "", css, flags=re.IGNORECASE)
            css = re.sub(r"behavior\s*:[^;]+;?", "", css, flags=re.IGNORECASE)
            if css.strip():
                self._chunks.append(f"<style>{css}</style>")
            self._style_buf.clear()
            return
        if low_tag not in _VOID_TAGS:
            self._chunks.append(f"</{low_tag}>")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_style:
            self._style_buf.append(data)
        else:
            self._chunks.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0 and not self._in_style:
            self._chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0 and not self._in_style:
            self._chunks.append(f"&#{name};")

    def get_html(self) -> str:
        return "".join(self._chunks)


def sanitize_email_html(raw_html: str | None) -> str:
    """Remove vetores XSS preservando a formatação visual legítima do e-mail."""
    if not raw_html:
        return ""
    parser = _SafeEmailHtmlParser()
    parser.feed(raw_html)
    parser.close()
    return parser.get_html()


def html_to_plain_text(raw_html: str | None) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<[ \t\r\n]*br[ \t\r\n]*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</[ \t\r\n]*(?:p|div|li|tr|h[1-6])[ \t\r\n]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^<>]+>", "", text)
    return html.unescape(text).strip()


def parse_dns_zone_records(domain_name: str, dns_zone_file: str | None) -> list[dict[str, Any]]:
    """Extrai registros DNS principais (MX, SPF, DKIM, DMARC) do dnsZoneFile retornado pelo Stalwart."""
    if not dns_zone_file:
        return []
    # Junta blocos multi-linha entre parênteses (ex.: DKIM RSA)
    joined = re.sub(
        r"\(\s*\n(.*?)\n\)",
        lambda m: " ".join(part.strip() for part in m.group(1).splitlines()),
        dns_zone_file,
        flags=re.DOTALL,
    )
    records: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for raw_line in joined.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        m_mx = re.match(r"^(\S+)\s+IN\s+MX\s+(\d+)\s+(\S+)$", line)
        if m_mx:
            host = m_mx.group(1).rstrip(".")
            prio = int(m_mx.group(2))
            val = m_mx.group(3).rstrip(".")
            key = ("MX", host, val)
            if key not in seen:
                seen.add(key)
                records.append({"record_type": "MX", "host": host, "value": val, "priority": prio})
            continue
        m_txt = re.match(r'^(\S+)\s+IN\s+TXT\s+(.+)$', line)
        if m_txt:
            host = m_txt.group(1).rstrip(".")
            parts = re.findall(r'"([^"]*)"', m_txt.group(2))
            val = "".join(parts) if parts else m_txt.group(2).strip()
            if "_domainkey" in host or "_dmarc" in host or host in (domain_name, f"mail.{domain_name}"):
                key = ("TXT", host, val)
                if key not in seen:
                    seen.add(key)
                    records.append({"record_type": "TXT", "host": host, "value": val, "priority": None})
            continue
    return records


class StalwartClient:
    """Cliente assíncrono JMAP + Admin REST/JMAP para o Stalwart Mail Server.

    Invariante crítica: todas as URLs são montadas estritamente sobre `settings.STALWART_BASE_URL`
    (endereço interno do servidor de e-mail), nunca seguindo `apiUrl`/`uploadUrl`/`downloadUrl`
    públicos anunciados em `/jmap/session`.
    """

    def __init__(
        self,
        base_url: str | None = None,
        admin_user: str | None = None,
        admin_password: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.base_url = (base_url if base_url is not None else settings.STALWART_BASE_URL).rstrip("/")
        self.admin_user = (admin_user if admin_user is not None else settings.STALWART_ADMIN_USER).strip()
        self.admin_password = admin_password if admin_password is not None else settings.STALWART_ADMIN_PASSWORD
        self.timeout = timeout

    def _require_configured(self) -> None:
        if not self.base_url or not self.admin_user or not self.admin_password:
            raise AppException(
                message="Integração com o servidor de e-mail Stalwart não configurada neste ambiente.",
                status_code=503,
                code="STALWART_NOT_CONFIGURED",
            )

    def _auth_header(self, mailbox_email: str | None = None) -> str:
        self._require_configured()
        username = f"{mailbox_email}%{self.admin_user}" if mailbox_email else self.admin_user
        token = base64.b64encode(f"{username}:{self.admin_password}".encode()).decode()
        return f"Basic {token}"

    async def jmap_call(
        self,
        using: list[str],
        method_calls: list[list[Any]],
        mailbox_email: str | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/jmap/"
        headers = {
            "Authorization": self._auth_header(mailbox_email),
            "Content-Type": "application/json",
        }
        payload = {"using": using, "methodCalls": method_calls}
        resp: httpx.Response | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(3):
                try:
                    resp = await client.post(url, json=payload, headers=headers)
                except httpx.HTTPError as exc:
                    raise AppException(
                        message=f"Falha ao conectar no servidor Stalwart: {exc}",
                        status_code=502,
                        code="STALWART_UNREACHABLE",
                    ) from exc
                if resp.status_code == 429:
                    retry_hint = _parse_retry_after_seconds(resp)
                    if attempt < 2:
                        delay = (
                            min(10.0, float(retry_hint))
                            if retry_hint is not None
                            else (1.5 * (2**attempt))
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise AppException(
                        message="Limite de requisições JMAP atingido no Stalwart (HTTP 429).",
                        status_code=429,
                        code="STALWART_RATE_LIMITED",
                        details={"retry_after": retry_hint} if retry_hint is not None else None,
                    )
                break

        assert resp is not None
        if resp.status_code == 401:
            raise AppException(
                message="Credencial administrativa recusada pelo Stalwart.",
                status_code=502,
                code="STALWART_AUTH_ERROR",
            )
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro JMAP do Stalwart (HTTP {resp.status_code}).",
                status_code=502,
                code="STALWART_JMAP_ERROR",
            )
        data = resp.json()
        if not isinstance(data, dict):
            raise AppException(message="Resposta JMAP inválida do Stalwart.", status_code=502)
        return data

    async def get_session(self, mailbox_email: str) -> dict[str, Any]:
        url = f"{self.base_url}/jmap/session"
        headers = {"Authorization": self._auth_header(mailbox_email)}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                raise AppException(
                    message=f"Falha ao consultar sessão JMAP no Stalwart: {exc}",
                    status_code=502,
                    code="STALWART_UNREACHABLE",
                ) from exc
        if resp.status_code >= 400:
            raise AppException(
                message=f"Sessão JMAP recusada para '{mailbox_email}' (HTTP {resp.status_code}).",
                status_code=502,
                code="STALWART_SESSION_ERROR",
            )
        data = resp.json()
        accounts = data.get("accounts") or {}
        primary_mail = (data.get("primaryAccounts") or {}).get("urn:ietf:params:jmap:mail")
        account_id = primary_mail or (next(iter(accounts.keys()), None))
        if not account_id:
            raise AppException(
                message=f"Conta JMAP '{mailbox_email}' não encontrada no Stalwart.",
                status_code=404,
                code="STALWART_ACCOUNT_NOT_FOUND",
            )
        return {
            "account_id": str(account_id),
            "state": str(data.get("state") or ""),
            "username": str(data.get("username") or mailbox_email),
        }

    # ------------------------------------------------------------------
    # Admin API (urn:stalwart:jmap)
    # ------------------------------------------------------------------

    async def admin_list_domains(self) -> list[dict[str, Any]]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Domain/get", {"ids": None}, "0"]],
        )
        return list(res["methodResponses"][0][1].get("list") or [])

    async def admin_create_domain(
        self,
        domain_name: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": domain_name.strip().lower(),
            "enable": True,
            "description": description or f"Domínio {domain_name}",
            "dkimManagement": {
                "@type": "Automatic",
                "algorithms": {
                    "Dkim1Ed25519Sha256": True,
                    "Dkim1RsaSha256": True,
                },
                "selectorTemplate": "v{version}-{algorithm}-{date-%Y%m%d}",
                "rotateAfter": 7776000000,
                "retireAfter": 604800000,
                "deleteAfter": 2592000000,
            },
            "dnsManagement": {"@type": "Manual"},
        }
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Domain/set", {"create": {"d0": payload}}, "0"]],
        )
        set_body = res["methodResponses"][0][1]
        not_created = set_body.get("notCreated") or {}
        if "d0" in not_created:
            raise AppException(
                message=f"Stalwart recusou a criação do domínio '{domain_name}': {not_created['d0']}",
                status_code=400,
                code="STALWART_DOMAIN_CREATE_FAILED",
            )
        created_id = (set_body.get("created") or {}).get("d0", {}).get("id")
        if not created_id:
            raise AppException(message="Stalwart não retornou o ID do domínio criado.", status_code=502)
        get_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Domain/get", {"ids": [created_id]}, "0"]],
        )
        items = list(get_res["methodResponses"][0][1].get("list") or [])
        return items[0] if items else {"id": created_id, "name": domain_name}

    async def admin_update_domain_catch_all(
        self,
        stalwart_domain_id: str,
        catch_all_address: str | None,
    ) -> dict[str, Any]:
        target_addr = catch_all_address.strip().lower() if catch_all_address and catch_all_address.strip() else None
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [
                [
                    "x:Domain/set",
                    {"update": {stalwart_domain_id: {"catchAllAddress": target_addr}}},
                    "0",
                ]
            ],
        )
        not_upd = res["methodResponses"][0][1].get("notUpdated") or {}
        if stalwart_domain_id in not_upd:
            raise AppException(
                message=f"Stalwart recusou atualizar o Pega-Tudo do domínio: {not_upd[stalwart_domain_id]}",
                status_code=400,
                code="STALWART_CATCHALL_UPDATE_FAILED",
            )
        get_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Domain/get", {"ids": [stalwart_domain_id]}, "0"]],
        )
        items = list(get_res["methodResponses"][0][1].get("list") or [])
        return items[0] if items else {"id": stalwart_domain_id, "catchAllAddress": target_addr}

    async def admin_list_accounts(self) -> list[dict[str, Any]]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Account/get", {"ids": None}, "0"]],
        )
        return list(res["methodResponses"][0][1].get("list") or [])

    async def admin_create_account(
        self,
        local_part: str,
        stalwart_domain_id: str,
        display_name: str,
        password: str,
        aliases: list[str],
        quota_bytes: int,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "@type": "User",
            "name": local_part.strip().lower(),
            "domainId": stalwart_domain_id,
            "description": display_name.strip(),
            "credentials": {
                "0": {
                    "@type": "Password",
                    "secret": password,
                    "allowedIps": {},
                }
            },
            "roles": {"@type": "User"},
            "permissions": {"@type": "Inherit"},
            "aliases": {a.strip().lower(): True for a in aliases if a.strip()},
            "quotas": {"maxDiskQuota": quota_bytes} if quota_bytes > 0 else {},
        }
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Account/set", {"create": {"a0": payload}}, "0"]],
        )
        set_body = res["methodResponses"][0][1]
        not_created = set_body.get("notCreated") or {}
        if "a0" in not_created:
            raise AppException(
                message=f"Stalwart recusou a criação da conta: {not_created['a0']}",
                status_code=400,
                code="STALWART_ACCOUNT_CREATE_FAILED",
            )
        created_id = (set_body.get("created") or {}).get("a0", {}).get("id")
        if not created_id:
            raise AppException(message="Stalwart não retornou o ID da conta criada.", status_code=502)
        get_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Account/get", {"ids": [created_id]}, "0"]],
        )
        items = list(get_res["methodResponses"][0][1].get("list") or [])
        return items[0] if items else {"id": created_id}

    async def admin_update_account(
        self,
        stalwart_account_id: str,
        display_name: str | None = None,
        password: str | None = None,
        aliases: list[str] | None = None,
        quota_bytes: int | None = None,
    ) -> None:
        patch: dict[str, Any] = {}
        if display_name is not None:
            patch["description"] = display_name.strip()
        if password:
            patch["credentials"] = {
                "0": {
                    "@type": "Password",
                    "secret": password,
                    "allowedIps": {},
                }
            }
        if aliases is not None:
            patch["aliases"] = {a.strip().lower(): True for a in aliases if a.strip()}
        if quota_bytes is not None:
            patch["quotas"] = {"maxDiskQuota": quota_bytes} if quota_bytes > 0 else {}
        if not patch:
            return
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            [["x:Account/set", {"update": {stalwart_account_id: patch}}, "0"]],
        )
        not_updated = res["methodResponses"][0][1].get("notUpdated") or {}
        if stalwart_account_id in not_updated:
            raise AppException(
                message=f"Falha ao atualizar conta no Stalwart: {not_updated[stalwart_account_id]}",
                status_code=400,
                code="STALWART_ACCOUNT_UPDATE_FAILED",
            )

    # ------------------------------------------------------------------
    # Mailboxes & Messages (RFC 8621 via Master Impersonation)
    # ------------------------------------------------------------------

    async def list_mailboxes(self, mailbox_email: str, stalwart_account_id: str) -> list[dict[str, Any]]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Mailbox/get", {"accountId": stalwart_account_id}, "0"]],
            mailbox_email=mailbox_email,
        )
        return list(res["methodResponses"][0][1].get("list") or [])

    async def create_mailbox(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        name: str,
        parent_id: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        obj: dict[str, Any] = {"name": name.strip(), "parentId": parent_id}
        if role:
            obj["role"] = role
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Mailbox/set", {"accountId": stalwart_account_id, "create": {"m0": obj}}, "0"]],
            mailbox_email=mailbox_email,
        )
        set_body = res["methodResponses"][0][1]
        if "m0" in (set_body.get("notCreated") or {}):
            raise AppException(
                message=f"Não foi possível criar a pasta '{name}': {set_body['notCreated']['m0']}",
                status_code=400,
            )
        created = (set_body.get("created") or {}).get("m0") or {}
        return {"id": created.get("id"), "name": name.strip(), "parentId": parent_id, "role": role}

    async def rename_mailbox(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        mailbox_id: str,
        name: str,
    ) -> None:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Mailbox/set", {"accountId": stalwart_account_id, "update": {mailbox_id: {"name": name.strip()}}}, "0"]],
            mailbox_email=mailbox_email,
        )
        not_upd = res["methodResponses"][0][1].get("notUpdated") or {}
        if mailbox_id in not_upd:
            raise AppException(message=f"Falha ao renomear pasta: {not_upd[mailbox_id]}", status_code=400)

    async def delete_mailbox(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        mailbox_id: str,
    ) -> None:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [
                [
                    "Mailbox/set",
                    {
                        "accountId": stalwart_account_id,
                        "destroy": [mailbox_id],
                        "onDestroyRemoveEmails": False,
                    },
                    "0",
                ]
            ],
            mailbox_email=mailbox_email,
        )
        not_del = res["methodResponses"][0][1].get("notDestroyed") or {}
        if mailbox_id in not_del:
            raise AppException(message=f"Falha ao remover pasta: {not_del[mailbox_id]}", status_code=400)

    async def query_threads(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        filter_obj: dict[str, Any],
        limit: int = 40,
        position: int = 0,
    ) -> dict[str, Any]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [
                [
                    "Email/query",
                    {
                        "accountId": stalwart_account_id,
                        "filter": filter_obj,
                        "sort": [{"property": "receivedAt", "isAscending": False}],
                        "collapseThreads": True,
                        "position": position,
                        "limit": limit,
                        "calculateTotal": True,
                    },
                    "0",
                ],
                [
                    "Email/get",
                    {
                        "accountId": stalwart_account_id,
                        "#ids": {"resultOf": "0", "name": "Email/query", "path": "/ids"},
                        "properties": [
                            "id",
                            "threadId",
                            "mailboxIds",
                            "keywords",
                            "receivedAt",
                            "sentAt",
                            "from",
                            "to",
                            "subject",
                            "preview",
                            "hasAttachment",
                        ],
                    },
                    "1",
                ],
                [
                    "Thread/get",
                    {
                        "accountId": stalwart_account_id,
                        "#ids": {"resultOf": "1", "name": "Email/get", "path": "/list/*/threadId"},
                    },
                    "2",
                ],
            ],
            mailbox_email=mailbox_email,
        )
        responses = {r[2]: r[1] for r in res.get("methodResponses", [])}
        q_res = responses.get("0") or {}
        e_res = responses.get("1") or {}
        t_res = responses.get("2") or {}
        thread_counts = {
            str(t.get("id")): len(t.get("emailIds") or [])
            for t in (t_res.get("list") or [])
        }
        return {
            "total": int(q_res.get("total") or len(e_res.get("list") or [])),
            "emails": list(e_res.get("list") or []),
            "thread_counts": thread_counts,
        }

    async def get_thread_detail(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        thread_id: str,
    ) -> list[dict[str, Any]]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [
                [
                    "Thread/get",
                    {"accountId": stalwart_account_id, "ids": [thread_id]},
                    "0",
                ],
                [
                    "Email/get",
                    {
                        "accountId": stalwart_account_id,
                        "#ids": {"resultOf": "0", "name": "Thread/get", "path": "/list/*/emailIds"},
                        "fetchAllBodyValues": True,
                        "bodyProperties": ["partId", "blobId", "size", "name", "type", "disposition", "cid", "subParts"],
                        "properties": [
                            "id",
                            "threadId",
                            "mailboxIds",
                            "keywords",
                            "size",
                            "receivedAt",
                            "sentAt",
                            "from",
                            "to",
                            "cc",
                            "bcc",
                            "replyTo",
                            "subject",
                            "preview",
                            "textBody",
                            "htmlBody",
                            "bodyValues",
                            "bodyStructure",
                            "attachments",
                            "messageId",
                            "inReplyTo",
                            "references",
                        ],
                    },
                    "1",
                ],
            ],
            mailbox_email=mailbox_email,
        )
        responses = {r[2]: r[1] for r in res.get("methodResponses", [])}
        if thread_id in (responses.get("0", {}).get("notFound") or []):
            raise NotFoundException(message="Conversa de e-mail não encontrada.")
        return list(responses.get("1", {}).get("list") or [])

    async def update_emails(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        updates: dict[str, dict[str, Any]] | None = None,
        destroy: list[str] | None = None,
    ) -> int:
        args: dict[str, Any] = {"accountId": stalwart_account_id}
        if updates:
            args["update"] = updates
        if destroy:
            args["destroy"] = destroy
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Email/set", args, "0"]],
            mailbox_email=mailbox_email,
        )
        body = res["methodResponses"][0][1]
        return len(body.get("updated") or {}) + len(body.get("destroyed") or [])

    async def upload_blob(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        data: bytes,
        content_type: str,
        *,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/jmap/upload/{stalwart_account_id}/"
        effective_ct = content_type or "application/octet-stream"
        target_label = (
            "da mensagem RFC822"
            if effective_ct.lower().startswith("message/rfc822")
            else "do anexo"
        )
        headers = {
            "Authorization": self._auth_header(mailbox_email),
            "Content-Type": effective_ct,
        }
        resp: httpx.Response | None = None
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            for attempt in range(3):
                resp = await client.post(url, content=data, headers=headers)
                if resp.status_code == 429:
                    retry_hint = _parse_retry_after_seconds(resp)
                    if attempt < 2:
                        delay = (
                            min(10.0, float(retry_hint))
                            if retry_hint is not None
                            else (1.5 * (2**attempt))
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise AppException(
                        message=(
                            f"Limite temporário de upload atingido no Stalwart (HTTP 429) "
                            f"ao enviar {target_label}."
                        ),
                        status_code=429,
                        code="STALWART_RATE_LIMITED",
                        details={"retry_after": retry_hint} if retry_hint is not None else None,
                    )
                break
        assert resp is not None
        if resp.status_code >= 400:
            raise AppException(
                message=f"Falha no upload {target_label} no Stalwart (HTTP {resp.status_code}).",
                status_code=502,
            )
        return dict(resp.json())

    async def find_email_by_message_id(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        message_id_header: str | None,
        *,
        received_at: str | None = None,
        subject: str | None = None,
    ) -> dict[str, Any] | None:
        """Localiza mensagem já existente no Stalwart pelo Message-ID via janela de receivedAt."""
        clean_mid = (message_id_header or "").strip().strip("<>").strip()
        if not clean_mid:
            return None

        filter_obj: dict[str, Any] = {}
        if received_at:
            try:
                dt = datetime.fromisoformat(received_at.strip().replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                dt_utc = dt.astimezone(UTC)
                filter_obj = {
                    "after": (dt_utc - timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "before": (dt_utc + timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            except ValueError:
                filter_obj = {}
        if not filter_obj and subject and subject.strip():
            filter_obj = {"subject": subject.strip()[:80]}

        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [
                [
                    "Email/query",
                    {"accountId": stalwart_account_id, "filter": filter_obj, "limit": 50},
                    "0",
                ],
                [
                    "Email/get",
                    {
                        "accountId": stalwart_account_id,
                        "#ids": {"resultOf": "0", "name": "Email/query", "path": "/ids"},
                        "properties": ["id", "messageId", "mailboxIds"],
                    },
                    "1",
                ],
            ],
            mailbox_email=mailbox_email,
        )
        responses = {r[2]: r[1] for r in res.get("methodResponses", []) if len(r) >= 3}
        items = list((responses.get("1") or {}).get("list") or [])
        for em in items:
            raw_mids = em.get("messageId") or []
            normalized_mids = {
                str(m).strip().strip("<>").strip() for m in raw_mids if str(m or "").strip()
            }
            if clean_mid in normalized_mids and em.get("id"):
                return {
                    "id": str(em["id"]),
                    "mailboxIds": dict(em.get("mailboxIds") or {}),
                }
        return None

    async def import_email(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        raw_rfc822: bytes,
        mailbox_ids: list[str],
        keywords: dict[str, bool] | None = None,
        received_at: str | None = None,
        timeout_seconds: float = 120.0,
    ) -> dict[str, Any]:
        """Importa uma mensagem RFC 5322/822 bruta para o Stalwart via JMAP Email/import."""
        if not mailbox_ids:
            raise AppException(
                message="Nenhuma pasta de destino informada para importação no Stalwart.",
                status_code=422,
                code="STALWART_IMPORT_NO_MAILBOX",
            )
        uploaded = await self.upload_blob(
            mailbox_email=mailbox_email,
            stalwart_account_id=stalwart_account_id,
            data=raw_rfc822,
            content_type="message/rfc822",
            timeout_seconds=timeout_seconds,
        )
        blob_id = str(uploaded.get("blobId") or "").strip()
        if not blob_id:
            raise AppException(
                message="Stalwart não retornou blobId ao enviar mensagem RFC822.",
                status_code=502,
                code="STALWART_IMPORT_ERROR",
            )

        email_obj: dict[str, Any] = {
            "blobId": blob_id,
            "mailboxIds": {str(mid): True for mid in mailbox_ids if str(mid).strip()},
            "keywords": {str(k): True for k, v in (keywords or {}).items() if v},
        }
        if received_at:
            email_obj["receivedAt"] = received_at

        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [
                [
                    "Email/import",
                    {
                        "accountId": stalwart_account_id,
                        "emails": {"imp0": email_obj},
                    },
                    "0",
                ]
            ],
            mailbox_email=mailbox_email,
        )
        body = (res.get("methodResponses") or [[None, {}]])[0][1]
        if not isinstance(body, dict):
            raise AppException(
                message="Resposta JMAP Email/import inválida do Stalwart.",
                status_code=502,
                code="STALWART_IMPORT_ERROR",
            )
        not_created = body.get("notCreated") or {}
        if "imp0" in not_created:
            err = not_created["imp0"] or {}
            err_type = str(err.get("type") or "")
            desc = str(err.get("description") or err_type or "Erro desconhecido no Stalwart.")
            if err_type == "tooLarge":
                raise AppException(
                    message=f"Mensagem excede o limite do Stalwart: {desc}",
                    status_code=413,
                    code="STALWART_IMPORT_TOO_LARGE",
                )
            if err_type == "overQuota":
                raise AppException(
                    message=f"Cota da caixa postal excedida no Stalwart: {desc}",
                    status_code=507,
                    code="STALWART_IMPORT_OVER_QUOTA",
                )
            if err_type in ("invalidEmail", "invalidProperties"):
                raise AppException(
                    message=f"Mensagem RFC822 inválida para o Stalwart ({err_type}): {desc}",
                    status_code=422,
                    code="STALWART_IMPORT_INVALID_EMAIL",
                )
            raise AppException(
                message=f"Erro ao importar e-mail no Stalwart ({err_type or 'unknown'}): {desc}",
                status_code=502,
                code="STALWART_IMPORT_ERROR",
            )
        created = (body.get("created") or {}).get("imp0") or {}
        return dict(created)

    async def download_blob(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        blob_id: str,
        filename: str,
        content_type: str,
    ) -> tuple[bytes, str]:
        safe_name = urllib.parse.quote(filename or "anexo")
        accept = urllib.parse.quote(content_type or "application/octet-stream")
        url = f"{self.base_url}/jmap/download/{stalwart_account_id}/{blob_id}/{safe_name}?accept={accept}"
        headers = {"Authorization": self._auth_header(mailbox_email)}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code == 404:
            raise NotFoundException(message="Anexo não encontrado no Stalwart.")
        if resp.status_code >= 400:
            raise AppException(
                message=f"Falha ao baixar anexo do Stalwart (HTTP {resp.status_code}).",
                status_code=502,
            )
        resolved_ct = resp.headers.get("content-type") or content_type or "application/octet-stream"
        return resp.content, resolved_ct

    async def ensure_identity(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        from_email: str,
        display_name: str,
    ) -> str:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:submission"],
            [["Identity/get", {"accountId": stalwart_account_id}, "0"]],
            mailbox_email=mailbox_email,
        )
        identities = list(res["methodResponses"][0][1].get("list") or [])
        target_email = from_email.strip().lower()
        for ident in identities:
            if str(ident.get("email") or "").strip().lower() == target_email:
                return str(ident["id"])
        create_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:submission"],
            [
                [
                    "Identity/set",
                    {
                        "accountId": stalwart_account_id,
                        "create": {
                            "i0": {
                                "name": display_name,
                                "email": target_email,
                            }
                        },
                    },
                    "0",
                ]
            ],
            mailbox_email=mailbox_email,
        )
        created = (create_res["methodResponses"][0][1].get("created") or {}).get("i0")
        if created and created.get("id"):
            return str(created["id"])
        if identities:
            return str(identities[0]["id"])
        raise AppException(message="Nenhuma identidade de envio disponível no Stalwart.", status_code=502)

    async def save_draft(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        drafts_mailbox_id: str,
        email_payload: dict[str, Any],
        previous_draft_id: str | None = None,
    ) -> dict[str, Any]:
        set_args: dict[str, Any] = {
            "accountId": stalwart_account_id,
            "create": {
                "d0": {
                    **email_payload,
                    "mailboxIds": {drafts_mailbox_id: True},
                    "keywords": {"$draft": True, "$seen": True},
                }
            },
        }
        if previous_draft_id:
            set_args["destroy"] = [previous_draft_id]
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Email/set", set_args, "0"]],
            mailbox_email=mailbox_email,
        )
        body = res["methodResponses"][0][1]
        if "d0" in (body.get("notCreated") or {}):
            raise AppException(message=f"Erro ao gravar rascunho: {body['notCreated']['d0']}", status_code=400)
        created = (body.get("created") or {}).get("d0") or {}
        return {"id": str(created.get("id") or ""), "threadId": created.get("threadId")}

    async def store_sent_copy(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        sent_mailbox_id: str,
        email_payload: dict[str, Any],
        previous_draft_id: str | None = None,
    ) -> dict[str, str]:
        """Grava uma cópia marcada como lida na pasta Sent do Stalwart após envio via SMTP."""
        set_args: dict[str, Any] = {
            "accountId": stalwart_account_id,
            "create": {
                "sent0": {
                    **email_payload,
                    "mailboxIds": {sent_mailbox_id: True},
                    "keywords": {"$seen": True},
                }
            },
        }
        if previous_draft_id:
            set_args["destroy"] = [previous_draft_id]

        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"],
            [["Email/set", set_args, "0"]],
            mailbox_email=mailbox_email,
        )
        body = res["methodResponses"][0][1]
        if "sent0" in (body.get("notCreated") or {}):
            raise AppException(
                message=f"Erro ao salvar cópia em Enviados no Stalwart: {body['notCreated']['sent0']}",
                status_code=400,
            )
        created = (body.get("created") or {}).get("sent0") or {}
        return {"email_id": str(created.get("id") or "")}

    async def send_email(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        drafts_mailbox_id: str,
        sent_mailbox_id: str,
        identity_id: str,
        email_payload: dict[str, Any],
        previous_draft_id: str | None = None,
    ) -> dict[str, str]:
        email_set_args: dict[str, Any] = {
            "accountId": stalwart_account_id,
            "create": {
                "msg": {
                    **email_payload,
                    "mailboxIds": {drafts_mailbox_id: True},
                    "keywords": {"$draft": True, "$seen": True},
                }
            },
        }
        if previous_draft_id:
            email_set_args["destroy"] = [previous_draft_id]

        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail", "urn:ietf:params:jmap:submission"],
            [
                ["Email/set", email_set_args, "0"],
                [
                    "EmailSubmission/set",
                    {
                        "accountId": stalwart_account_id,
                        "create": {
                            "sub": {
                                "identityId": identity_id,
                                "emailId": "#msg",
                            }
                        },
                        "onSuccessUpdateEmail": {
                            "#sub": {
                                f"mailboxIds/{drafts_mailbox_id}": None,
                                f"mailboxIds/{sent_mailbox_id}": True,
                                "keywords/$draft": None,
                            }
                        },
                    },
                    "1",
                ],
            ],
            mailbox_email=mailbox_email,
        )
        responses = {r[2]: r[1] for r in res.get("methodResponses", [])}
        email_res = responses.get("0") or {}
        sub_res = responses.get("1") or {}
        if "msg" in (email_res.get("notCreated") or {}):
            raise AppException(message=f"Falha ao montar e-mail: {email_res['notCreated']['msg']}", status_code=400)
        if "sub" in (sub_res.get("notCreated") or {}):
            raise AppException(message=f"Falha ao submeter envio SMTP/JMAP: {sub_res['notCreated']['sub']}", status_code=400)
        created_email = (email_res.get("created") or {}).get("msg") or {}
        created_sub = (sub_res.get("created") or {}).get("sub") or {}
        return {
            "email_id": str(created_email.get("id") or ""),
            "submission_id": str(created_sub.get("id") or ""),
        }

    async def get_vacation_response(self, mailbox_email: str, stalwart_account_id: str) -> dict[str, Any]:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:vacationresponse"],
            [["VacationResponse/get", {"accountId": stalwart_account_id, "ids": ["singleton"]}, "0"]],
            mailbox_email=mailbox_email,
        )
        items = list(res["methodResponses"][0][1].get("list") or [])
        return items[0] if items else {"id": "singleton", "isEnabled": False}

    async def set_vacation_response(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        patch: dict[str, Any],
    ) -> None:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:vacationresponse"],
            [["VacationResponse/set", {"accountId": stalwart_account_id, "update": {"singleton": patch}}, "0"]],
            mailbox_email=mailbox_email,
        )
        not_upd = res["methodResponses"][0][1].get("notUpdated") or {}
        if "singleton" in not_upd:
            raise AppException(message=f"Erro ao salvar resposta de férias: {not_upd['singleton']}", status_code=400)

    async def _find_managed_sieve_script(
        self, mailbox_email: str, stalwart_account_id: str
    ) -> dict[str, Any] | None:
        res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:sieve"],
            [["SieveScript/get", {"accountId": stalwart_account_id}, "0"]],
            mailbox_email=mailbox_email,
        )
        scripts = list(res["methodResponses"][0][1].get("list") or [])
        return next(
            (s for s in scripts if str(s.get("name") or "") == MANAGED_FORWARD_SCRIPT_NAME),
            None,
        )

    async def _read_managed_sieve_config(
        self, mailbox_email: str, stalwart_account_id: str
    ) -> dict[str, Any]:
        target = await self._find_managed_sieve_script(mailbox_email, stalwart_account_id)
        if not target or not target.get("blobId"):
            return {
                "forward_to": [],
                "keep_copy": True,
                "skip_spam": True,
                "allowlist": [],
                "forwarding_enabled": True,
            }
        raw_bytes, _ = await self.download_blob(
            mailbox_email,
            stalwart_account_id,
            str(target["blobId"]),
            f"{MANAGED_FORWARD_SCRIPT_NAME}.sieve",
            "application/sieve",
        )
        return parse_forwarding_sieve_script(raw_bytes.decode("utf-8", errors="ignore"))

    async def _delete_managed_sieve_script(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        existing: dict[str, Any] | None,
    ) -> None:
        if not existing or not existing.get("id"):
            return
        calls: list[list[Any]] = []
        if existing.get("isActive"):
            calls.append(
                [
                    "SieveScript/set",
                    {"accountId": stalwart_account_id, "onSuccessDeactivateScript": True},
                    "0",
                ]
            )
        calls.append(
            [
                "SieveScript/set",
                {"accountId": stalwart_account_id, "destroy": [existing["id"]]},
                "1",
            ]
        )
        await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:sieve"],
            calls,
            mailbox_email=mailbox_email,
        )

    async def _write_managed_sieve_script(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        script_src: str,
        *,
        existing: dict[str, Any] | None,
        activate: bool,
    ) -> None:
        uploaded = await self.upload_blob(
            mailbox_email,
            stalwart_account_id,
            script_src.encode("utf-8"),
            "application/sieve",
        )
        blob_id = str(uploaded.get("blobId") or "")
        if not blob_id:
            raise AppException(message="Stalwart não retornou blobId do script Sieve.", status_code=502)

        val_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:sieve"],
            [["SieveScript/validate", {"accountId": stalwart_account_id, "blobId": blob_id}, "0"]],
            mailbox_email=mailbox_email,
        )
        val_err = (val_res["methodResponses"][0][1] or {}).get("error")
        if val_err:
            raise AppException(
                message=f"Script Sieve inválido no Stalwart: {val_err}",
                status_code=400,
                code="STALWART_SIEVE_INVALID",
            )

        set_args: dict[str, Any] = {"accountId": stalwart_account_id}
        if existing and existing.get("id"):
            script_id = str(existing["id"])
            set_args["update"] = {script_id: {"blobId": blob_id}}
            if activate:
                set_args["onSuccessActivateScript"] = script_id
            elif existing.get("isActive"):
                set_args["onSuccessDeactivateScript"] = True
        else:
            set_args["create"] = {"s0": {"name": MANAGED_FORWARD_SCRIPT_NAME, "blobId": blob_id}}
            if activate:
                set_args["onSuccessActivateScript"] = "#s0"

        set_res = await self.jmap_call(
            ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:sieve"],
            [["SieveScript/set", set_args, "0"]],
            mailbox_email=mailbox_email,
        )
        set_body = set_res["methodResponses"][0][1]
        for err_key in ("notCreated", "notUpdated"):
            if set_body.get(err_key):
                raise AppException(
                    message=f"Stalwart recusou salvar regra Sieve ({err_key}): {set_body[err_key]}",
                    status_code=400,
                )

    async def get_forwarding_rule(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
    ) -> dict[str, Any]:
        target = await self._find_managed_sieve_script(mailbox_email, stalwart_account_id)
        if not target:
            return {
                "is_enabled": False,
                "forward_to": [],
                "keep_copy": True,
                "skip_spam": True,
                "allowlist": [],
            }
        parsed = await self._read_managed_sieve_config(mailbox_email, stalwart_account_id)
        return {
            "is_enabled": bool(target.get("isActive"))
            and bool(parsed.get("forwarding_enabled", True))
            and bool(parsed.get("forward_to")),
            "forward_to": parsed.get("forward_to", []),
            "keep_copy": bool(parsed.get("keep_copy", True)),
            "skip_spam": bool(parsed.get("skip_spam", True)),
            "allowlist": parsed.get("allowlist", []),
        }

    async def set_forwarding_rule(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        *,
        is_enabled: bool,
        forward_to: list[str],
        keep_copy: bool = True,
        skip_spam: bool = True,
    ) -> dict[str, Any]:
        clean_targets = _normalize_forward_targets(forward_to)
        existing = await self._find_managed_sieve_script(mailbox_email, stalwart_account_id)
        parsed = await self._read_managed_sieve_config(mailbox_email, stalwart_account_id)
        allowlist = list(parsed.get("allowlist") or [])

        if not clean_targets:
            if is_enabled:
                raise AppException(
                    message="Informe ao menos um e-mail de destino para ativar o encaminhamento.",
                    status_code=400,
                )
            if allowlist:
                script_src = build_managed_sieve_script(
                    [],
                    keep_copy=keep_copy,
                    skip_spam=skip_spam,
                    allowlist_senders=allowlist,
                    forwarding_enabled=False,
                )
                await self._write_managed_sieve_script(
                    mailbox_email,
                    stalwart_account_id,
                    script_src,
                    existing=existing,
                    activate=True,
                )
            else:
                await self._delete_managed_sieve_script(
                    mailbox_email, stalwart_account_id, existing
                )
            return {
                "is_enabled": False,
                "forward_to": [],
                "keep_copy": bool(keep_copy),
                "skip_spam": bool(skip_spam),
                "allowlist": allowlist,
            }

        script_src = build_managed_sieve_script(
            clean_targets,
            keep_copy=keep_copy,
            skip_spam=skip_spam,
            allowlist_senders=allowlist,
            forwarding_enabled=is_enabled,
        )
        await self._write_managed_sieve_script(
            mailbox_email,
            stalwart_account_id,
            script_src,
            existing=existing,
            activate=bool(is_enabled) or bool(allowlist),
        )
        return {
            "is_enabled": bool(is_enabled),
            "forward_to": clean_targets,
            "keep_copy": bool(keep_copy),
            "skip_spam": bool(skip_spam),
            "allowlist": allowlist,
        }

    async def set_spam_allowlist(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        senders: list[str],
    ) -> dict[str, Any]:
        """Sincroniza a lista de remetentes 'não é spam' no script Sieve gerenciado."""
        allowlist = _normalize_allowlist_senders(senders)
        existing = await self._find_managed_sieve_script(mailbox_email, stalwart_account_id)
        parsed = await self._read_managed_sieve_config(mailbox_email, stalwart_account_id)
        forward_to = list(parsed.get("forward_to") or [])
        keep_copy = bool(parsed.get("keep_copy", True))
        skip_spam = bool(parsed.get("skip_spam", True))
        forwarding_enabled = bool(parsed.get("forwarding_enabled", True))

        if not forward_to and not allowlist:
            await self._delete_managed_sieve_script(mailbox_email, stalwart_account_id, existing)
            return {"allowlist": []}

        script_src = build_managed_sieve_script(
            forward_to if forwarding_enabled else [],
            keep_copy=keep_copy,
            skip_spam=skip_spam,
            allowlist_senders=allowlist,
            forwarding_enabled=forwarding_enabled,
        )
        await self._write_managed_sieve_script(
            mailbox_email,
            stalwart_account_id,
            script_src,
            existing=existing,
            activate=bool(allowlist) or (forwarding_enabled and bool(forward_to)),
        )
        return {"allowlist": allowlist}
