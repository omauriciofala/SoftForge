"""Testes automatizados da fatia `webmail` (App E-mail — Stalwart JMAP)."""
# ruff: noqa: ARG002

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException
from src.slices.webmail import service as webmail_service
from src.slices.webmail import smtp_client
from src.slices.webmail.models import WebmailSpamAllowlist, WebmailUserSmtpConfig
from src.slices.webmail.stalwart_client import (
    build_forwarding_sieve_script,
    parse_forwarding_sieve_script,
    sanitize_email_html,
)


class FakeStalwartClient:
    """Simula Stalwart JMAP + Management API em memória com assinaturas reais de StalwartClient."""

    def __init__(self) -> None:
        self.domains: dict[str, dict[str, Any]] = {
            "uai21.com": {
                "id": "dom-uai21",
                "name": "uai21.com",
                "@type": "Domain",
                "enable": True,
                "description": "UAI21",
                "dnsZoneFile": '; SPF\nuai21.com. 3600 IN TXT "v=spf1 mx ~all"\ndefault._domainkey.uai21.com. 3600 IN TXT "v=DKIM1; k=rsa; p=FAKE"\n',
            }
        }
        self.principals: dict[str, dict[str, Any]] = {
            "contato@uai21.com": {
                "id": "c",
                "@type": "User",
                "name": "contato",
                "domainId": "dom-uai21",
                "emailAddress": "contato@uai21.com",
                "description": "Contato UAI21",
                "aliases": {"atendimento@uai21.com": True},
                "quotas": {"disk": 2147483648},
                "usedDiskQuota": 1024,
            },
            "devuser@uai21.com": {
                "id": "d",
                "@type": "User",
                "name": "devuser",
                "domainId": "dom-uai21",
                "emailAddress": "devuser@uai21.com",
                "description": "Dev User",
                "aliases": {},
                "quotas": {"disk": 1073741824},
                "usedDiskQuota": 512,
            },
        }
        self.mailboxes: dict[str, list[dict[str, Any]]] = {
            "c": [
                {
                    "id": "mb-in-c",
                    "name": "Inbox",
                    "role": "inbox",
                    "parentId": None,
                    "totalEmails": 1,
                    "unreadEmails": 1,
                    "totalThreads": 1,
                    "unreadThreads": 1,
                },
                {
                    "id": "mb-sent-c",
                    "name": "Sent Items",
                    "role": "sent",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
                {
                    "id": "mb-drafts-c",
                    "name": "Drafts",
                    "role": "drafts",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
                {
                    "id": "mb-arch-c",
                    "name": "Archive",
                    "role": "archive",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
                {
                    "id": "mb-trash-c",
                    "name": "Deleted Items",
                    "role": "trash",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
            ],
            "d": [
                {
                    "id": "mb-in-d",
                    "name": "Inbox",
                    "role": "inbox",
                    "parentId": None,
                    "totalEmails": 1,
                    "unreadEmails": 0,
                    "totalThreads": 1,
                    "unreadThreads": 0,
                },
                {
                    "id": "mb-drafts-d",
                    "name": "Drafts",
                    "role": "drafts",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
                {
                    "id": "mb-sent-d",
                    "name": "Sent Items",
                    "role": "sent",
                    "parentId": None,
                    "totalEmails": 0,
                    "unreadEmails": 0,
                    "totalThreads": 0,
                    "unreadThreads": 0,
                },
            ],
        }
        self.emails: dict[str, dict[str, Any]] = {
            "c:em-1": {
                "id": "em-1",
                "threadId": "th-1",
                "mailboxIds": {"mb-in-c": True},
                "keywords": {"$flagged": True},
                "from": [{"name": "Cliente Externo", "email": "cliente@empresa.com"}],
                "to": [{"name": "Contato", "email": "contato@uai21.com"}],
                "cc": [],
                "bcc": [],
                "replyTo": [],
                "subject": "Proposta Comercial #101",
                "preview": "Segue proposta com script...",
                "receivedAt": "2026-11-20T18:00:00Z",
                "sentAt": "2026-11-20T18:00:00Z",
                "hasAttachment": True,
                "messageId": ["<msg-1@empresa.com>"],
                "references": [],
                "htmlBody": [{"partId": "1", "type": "text/html"}],
                "textBody": [{"partId": "2", "type": "text/plain"}],
                "attachments": [
                    {
                        "blobId": "blob-pdf-1",
                        "partId": "3",
                        "name": "proposta.pdf",
                        "type": "application/pdf",
                        "size": 12,
                        "disposition": "attachment",
                    }
                ],
                "bodyValues": {
                    "1": {
                        "value": '<p onclick="evil()">Olá <strong>Equipe</strong></p><script>alert(1)</script><a href="javascript:alert(2)">link</a>'
                    },
                    "2": {"value": "Olá Equipe"},
                },
            },
            "d:em-2": {
                "id": "em-2",
                "threadId": "th-2",
                "mailboxIds": {"mb-in-d": True},
                "keywords": {"$seen": True},
                "from": [{"name": "Sistema", "email": "noreply@parceiro.com"}],
                "to": [{"name": "Dev User", "email": "devuser@uai21.com"}],
                "cc": [],
                "bcc": [],
                "replyTo": [],
                "subject": "Alerta Técnico",
                "preview": "Tudo operacional.",
                "receivedAt": "2026-11-20T17:00:00Z",
                "sentAt": "2026-11-20T17:00:00Z",
                "hasAttachment": False,
                "messageId": ["<msg-2@parceiro.com>"],
                "references": [],
                "htmlBody": [],
                "textBody": [{"partId": "2", "type": "text/plain"}],
                "attachments": [],
                "bodyValues": {"2": {"value": "Tudo operacional."}},
            },
        }
        self.blobs: dict[str, tuple[bytes, str]] = {
            "blob-pdf-1": (b"%PDF-1.4FAKE", "application/pdf"),
        }
        self.vacation: dict[str, dict[str, Any]] = {
            "c": {
                "id": "singleton",
                "isEnabled": False,
                "fromDate": None,
                "toDate": None,
                "subject": None,
                "textBody": None,
                "htmlBody": None,
            }
        }
        self.forwarding: dict[str, dict[str, Any]] = {}
        self.sent_calls: list[dict[str, Any]] = []
        self.stored_sent_calls: list[dict[str, Any]] = []

    async def get_session(self, mailbox_email: str) -> dict[str, Any]:
        principal = self.principals.get(mailbox_email.strip().lower())
        return {
            "account_id": str((principal or {}).get("id") or ""),
            "state": "state-1",
            "username": mailbox_email,
        }

    async def admin_list_domains(self) -> list[dict[str, Any]]:
        return list(self.domains.values())

    async def admin_create_domain(
        self, domain_name: str, description: str | None = None
    ) -> dict[str, Any]:
        rec = {
            "id": f"dom-{len(self.domains) + 1}",
            "name": domain_name.strip().lower(),
            "@type": "Domain",
            "enable": True,
            "description": description or "",
            "dnsZoneFile": f"{domain_name}. 3600 IN TXT \"v=spf1 mx ~all\"\n",
        }
        self.domains[domain_name.strip().lower()] = rec
        return rec

    async def admin_list_accounts(self) -> list[dict[str, Any]]:
        return list(self.principals.values())

    async def admin_create_account(
        self,
        local_part: str,
        stalwart_domain_id: str,
        display_name: str,
        password: str,
        aliases: list[str],
        quota_bytes: int,
    ) -> dict[str, Any]:
        dom = next((d for d in self.domains.values() if d["id"] == stalwart_domain_id), None)
        domain_name = dom["name"] if dom else "uai21.com"
        email_addr = f"{local_part.strip().lower()}@{domain_name}"
        acc_id = f"u-{len(self.principals) + 1}"
        rec = {
            "id": acc_id,
            "@type": "User",
            "name": local_part.strip().lower(),
            "domainId": stalwart_domain_id,
            "emailAddress": email_addr,
            "description": display_name,
            "aliases": {a.strip().lower(): True for a in aliases if a.strip()},
            "quotas": {"disk": quota_bytes} if quota_bytes > 0 else {},
            "usedDiskQuota": 0,
        }
        self.principals[email_addr] = rec
        self.mailboxes[acc_id] = [
            {
                "id": f"mb-in-{acc_id}",
                "name": "Inbox",
                "role": "inbox",
                "parentId": None,
                "totalEmails": 0,
                "unreadEmails": 0,
                "totalThreads": 0,
                "unreadThreads": 0,
            },
            {
                "id": f"mb-drafts-{acc_id}",
                "name": "Drafts",
                "role": "drafts",
                "parentId": None,
                "totalEmails": 0,
                "unreadEmails": 0,
                "totalThreads": 0,
                "unreadThreads": 0,
            },
            {
                "id": f"mb-sent-{acc_id}",
                "name": "Sent Items",
                "role": "sent",
                "parentId": None,
                "totalEmails": 0,
                "unreadEmails": 0,
                "totalThreads": 0,
                "unreadThreads": 0,
            },
        ]
        return rec

    async def admin_update_account(
        self,
        stalwart_account_id: str,
        display_name: str | None = None,
        password: str | None = None,
        aliases: list[str] | None = None,
        quota_bytes: int | None = None,
    ) -> None:
        for item in self.principals.values():
            if item["id"] == stalwart_account_id:
                if display_name is not None:
                    item["description"] = display_name
                if aliases is not None:
                    item["aliases"] = {a.strip().lower(): True for a in aliases if a.strip()}
                if quota_bytes is not None:
                    item["quotas"] = {"disk": quota_bytes} if quota_bytes > 0 else {}

    async def list_mailboxes(self, mailbox_email: str, stalwart_account_id: str) -> list[dict[str, Any]]:
        return list(self.mailboxes.get(stalwart_account_id, []))

    async def create_mailbox(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        name: str,
        parent_id: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        mb = {
            "id": f"mb-custom-{len(self.mailboxes.get(stalwart_account_id, [])) + 1}",
            "name": name,
            "role": role,
            "parentId": parent_id,
            "totalEmails": 0,
            "unreadEmails": 0,
            "totalThreads": 0,
            "unreadThreads": 0,
        }
        self.mailboxes.setdefault(stalwart_account_id, []).append(mb)
        return mb

    async def rename_mailbox(
        self, mailbox_email: str, stalwart_account_id: str, mailbox_id: str, name: str
    ) -> None:
        for mb in self.mailboxes.get(stalwart_account_id, []):
            if mb["id"] == mailbox_id:
                mb["name"] = name

    async def delete_mailbox(
        self, mailbox_email: str, stalwart_account_id: str, mailbox_id: str
    ) -> None:
        self.mailboxes[stalwart_account_id] = [
            mb for mb in self.mailboxes.get(stalwart_account_id, []) if mb["id"] != mailbox_id
        ]

    async def query_threads(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        filter_obj: dict[str, Any],
        limit: int = 40,
        position: int = 0,
    ) -> dict[str, Any]:
        matching = [
            em for key, em in self.emails.items() if key.startswith(f"{stalwart_account_id}:")
        ]

        def _has_addr(em: dict[str, Any], field: str, target: str) -> bool:
            needle = target.strip().lower()
            return any(
                str(entry.get("email") or "").strip().lower() == needle
                for entry in (em.get(field) or [])
            )

        def _matches(em: dict[str, Any], cond: dict[str, Any]) -> bool:
            if not cond:
                return True
            if "operator" in cond:
                op = str(cond["operator"]).upper()
                sub = cond.get("conditions") or []
                if op == "OR":
                    return any(_matches(em, child) for child in sub)
                return all(_matches(em, child) for child in sub)
            if "inMailbox" in cond and cond["inMailbox"] not in em.get("mailboxIds", {}):
                return False
            if "notInMailbox" in cond and cond["notInMailbox"] in em.get("mailboxIds", {}):
                return False
            if "hasKeyword" in cond and not em.get("keywords", {}).get(cond["hasKeyword"]):
                return False
            if "notKeyword" in cond and em.get("keywords", {}).get(cond["notKeyword"]):
                return False
            if "hasAttachment" in cond and bool(em.get("hasAttachment")) is not bool(cond["hasAttachment"]):
                return False
            if (
                "text" in cond
                and cond["text"].lower()
                not in (em.get("subject", "") + " " + em.get("preview", "")).lower()
            ):
                return False
            for addr_field in ("from", "to", "cc", "bcc"):
                if addr_field in cond and not _has_addr(em, addr_field, cond[addr_field]):
                    return False
            return True

        filtered = [em for em in matching if _matches(em, filter_obj)]
        return {
            "total": len(filtered),
            "emails": filtered[position : position + limit],
            "thread_counts": {em["threadId"]: 1 for em in filtered},
        }

    async def get_thread_detail(
        self, mailbox_email: str, stalwart_account_id: str, thread_id: str
    ) -> list[dict[str, Any]]:
        return [
            em
            for key, em in self.emails.items()
            if key.startswith(f"{stalwart_account_id}:") and em["threadId"] == thread_id
        ]

    async def update_emails(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        updates: dict[str, dict[str, Any]] | None = None,
        destroy: list[str] | None = None,
    ) -> int:
        cnt = 0
        for eid, patch in (updates or {}).items():
            em = self.emails.get(f"{stalwart_account_id}:{eid}")
            if em:
                for k, v in patch.items():
                    if k == "mailboxIds":
                        em["mailboxIds"] = v
                    elif k.startswith("keywords/"):
                        kw = k.split("/", 1)[1]
                        em.setdefault("keywords", {})[kw] = v
                cnt += 1
        for did in destroy or []:
            if self.emails.pop(f"{stalwart_account_id}:{did}", None) is not None:
                cnt += 1
        return cnt

    async def upload_blob(
        self, mailbox_email: str, stalwart_account_id: str, data: bytes, content_type: str
    ) -> dict[str, Any]:
        blob_id = f"blob-up-{len(self.blobs) + 1}"
        self.blobs[blob_id] = (data, content_type)
        return {"blobId": blob_id, "type": content_type, "size": len(data)}

    async def download_blob(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        blob_id: str,
        filename: str,
        content_type: str,
    ) -> tuple[bytes, str]:
        return self.blobs.get(blob_id, (b"", content_type))

    async def ensure_identity(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        from_email: str,
        display_name: str,
    ) -> str:
        return "ident-1"

    async def save_draft(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        drafts_mailbox_id: str,
        email_payload: dict[str, Any],
        previous_draft_id: str | None = None,
    ) -> dict[str, Any]:
        eid = f"draft-{len(self.emails) + 1}"
        self.emails[f"{stalwart_account_id}:{eid}"] = {
            "id": eid,
            "threadId": f"th-{eid}",
            "mailboxIds": {drafts_mailbox_id: True},
            "keywords": {"$draft": True, "$seen": True},
            "from": email_payload.get("from", []),
            "to": email_payload.get("to", []),
            "cc": email_payload.get("cc", []),
            "bcc": email_payload.get("bcc", []),
            "replyTo": [],
            "subject": email_payload.get("subject", ""),
            "preview": "",
            "receivedAt": "2026-11-20T19:00:00Z",
            "sentAt": "2026-11-20T19:00:00Z",
            "hasAttachment": bool(email_payload.get("attachments")),
            "messageId": [f"<{eid}@uai21.com>"],
            "references": email_payload.get("references", []),
            "htmlBody": email_payload.get("htmlBody", []),
            "textBody": email_payload.get("textBody", []),
            "attachments": email_payload.get("attachments", []),
            "bodyValues": email_payload.get("bodyValues", {}),
        }
        return {"id": eid, "threadId": f"th-{eid}"}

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
        self.sent_calls.append(
            {
                "mailbox_email": mailbox_email,
                "stalwart_account_id": stalwart_account_id,
                "email_payload": email_payload,
            }
        )
        return {
            "email_id": f"sent-{len(self.sent_calls)}",
            "submission_id": f"sub-{len(self.sent_calls)}",
        }

    async def store_sent_copy(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        sent_mailbox_id: str,
        email_payload: dict[str, Any],
        previous_draft_id: str | None = None,
    ) -> dict[str, str]:
        self.stored_sent_calls.append(
            {
                "mailbox_email": mailbox_email,
                "stalwart_account_id": stalwart_account_id,
                "sent_mailbox_id": sent_mailbox_id,
                "email_payload": email_payload,
                "previous_draft_id": previous_draft_id,
            }
        )
        return {"email_id": f"stored-sent-{len(self.stored_sent_calls)}"}

    async def get_vacation_response(
        self, mailbox_email: str, stalwart_account_id: str
    ) -> dict[str, Any]:
        return dict(self.vacation.get(stalwart_account_id, {"id": "singleton", "isEnabled": False}))

    async def set_vacation_response(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        patch: dict[str, Any],
    ) -> None:
        current = dict(self.vacation.get(stalwart_account_id, {"id": "singleton", "isEnabled": False}))
        current.update(patch)
        self.vacation[stalwart_account_id] = current

    async def admin_update_domain_catch_all(
        self,
        stalwart_domain_id: str,
        catch_all_address: str | None,
    ) -> dict[str, Any]:
        for dom in self.domains.values():
            if dom["id"] == stalwart_domain_id:
                dom["catchAllAddress"] = catch_all_address
                return dom
        return {"id": stalwart_domain_id, "catchAllAddress": catch_all_address}

    async def get_forwarding_rule(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
    ) -> dict[str, Any]:
        return dict(
            self.forwarding.get(
                stalwart_account_id,
                {"is_enabled": False, "forward_to": [], "keep_copy": True, "skip_spam": True},
            )
        )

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
        script = build_forwarding_sieve_script(
            forward_to, keep_copy=keep_copy, skip_spam=skip_spam
        )
        parsed = parse_forwarding_sieve_script(script)
        previous = self.forwarding.get(stalwart_account_id) or {}
        state = {
            "is_enabled": bool(is_enabled),
            "forward_to": parsed["forward_to"],
            "keep_copy": parsed["keep_copy"],
            "skip_spam": parsed["skip_spam"],
            "allowlist": list(previous.get("allowlist") or []),
            "sieve_script": script,
        }
        self.forwarding[stalwart_account_id] = state
        return {k: v for k, v in state.items() if k != "sieve_script"}

    async def set_spam_allowlist(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        senders: list[str],
    ) -> dict[str, Any]:
        normalized = [str(s).strip().lower() for s in senders if str(s).strip()]
        previous = self.forwarding.get(stalwart_account_id) or {}
        state = {**previous, "allowlist": normalized}
        state.setdefault("is_enabled", False)
        state.setdefault("forward_to", [])
        state.setdefault("keep_copy", True)
        state.setdefault("skip_spam", True)
        self.forwarding[stalwart_account_id] = state
        return {"allowlist": normalized}


async def _register_and_login(client: AsyncClient, email: str, full_name: str) -> dict[str, str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_sanitize_email_html_removes_xss_vectors() -> None:
    dirty = (
        '<p onclick="alert(1)">Oi <b>Mundo</b></p>'
        "<script>fetch('https://evil')</script>"
        '<a href="javascript:alert(9)">Clique</a>'
        '<img src="data:image/svg+xml,<svg onload=alert(1)>" />'
    )
    clean = sanitize_email_html(dirty)
    assert "<script" not in clean.lower()
    assert "onclick" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert "svg+xml" not in clean.lower()
    assert "<b>Mundo</b>" in clean


@pytest.mark.asyncio
async def test_webmail_sync_acl_threads_attachments_storage_and_mcp(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    owner_headers = await _register_and_login(client, "owner_mail@uai21.com", "Owner Mail")
    dev_headers = await _register_and_login(client, "devuser@uai21.com", "Dev User")
    outsider_headers = await _register_and_login(client, "outsider_mail@uai21.com", "Outsider")

    ws1 = (
        await client.post("/api/v1/workspaces", json={"name": "Mail WS"}, headers=owner_headers)
    ).json()
    ws_id = ws1["id"]

    ws2 = (
        await client.post("/api/v1/workspaces", json={"name": "Outro WS"}, headers=outsider_headers)
    ).json()

    # Convidar e aceitar devuser no ws1 como MEMBER
    inv = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": "devuser@uai21.com", "role": "member"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    tok = inv.json()["token"]
    acc_inv = await client.post(
        "/api/v1/workspaces/invites/accept",
        json={"token": tok},
        headers=dev_headers,
    )
    assert acc_inv.status_code == 200

    # Multi-tenant isolation
    forbidden_res = await client.get(
        f"/api/v1/workspaces/{ws2['id']}/webmail/state", headers=owner_headers
    )
    assert forbidden_res.status_code == 403

    # Admin sync Stalwart -> provisiona uai21.com, contato@uai21.com (shared) e devuser@uai21.com (personal por match email)
    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/sync",
        headers=owner_headers,
    )
    assert sync_res.status_code == 200
    sync_data = sync_res.json()
    assert sync_data["domains_synced"] >= 1
    assert sync_data["accounts_synced"] >= 2

    accounts_by_email = {a["email_address"]: a for a in sync_data["accounts"]}
    contato = accounts_by_email["contato@uai21.com"]
    dev_acc = accounts_by_email["devuser@uai21.com"]
    assert contato["account_type"] == "shared"
    assert dev_acc["account_type"] == "personal"

    # Isolamento estrito: mesmo como Owner, owner_mail NÃO enxerga devuser@uai21.com na visão pessoal
    owner_me = await client.get("/api/v1/auth/me", headers=owner_headers)
    assert owner_me.status_code == 200
    owner_user_id = owner_me.json()["id"]

    owner_state = await client.get(f"/api/v1/workspaces/{ws_id}/webmail/state", headers=owner_headers)
    assert owner_state.status_code == 200
    assert owner_state.json()["personal_accounts"] == []
    assert [a["email_address"] for a in owner_state.json()["shared_accounts"]] == ["contato@uai21.com"]
    assert (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/webmail/threads/{dev_acc['id']}/th-2",
            headers=owner_headers,
        )
    ).status_code == 403

    # Revoga acesso da equipe em contato@uai21.com: devuser passa a não vê-la e recebe 403 em get_thread
    revoke_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts/{contato['id']}/members",
        json={"members": []},
        headers=owner_headers,
    )
    assert revoke_res.status_code == 200

    dev_state_before = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/state", headers=dev_headers
    )
    assert dev_state_before.status_code == 200
    assert [a["email_address"] for a in dev_state_before.json()["accounts"]] == ["devuser@uai21.com"]
    assert [a["email_address"] for a in dev_state_before.json()["personal_accounts"]] == [
        "devuser@uai21.com"
    ]
    assert dev_state_before.json()["shared_accounts"] == []

    blocked_thread = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/{contato['id']}/th-1",
        headers=dev_headers,
    )
    assert blocked_thread.status_code == 403

    # Concede acesso a devuser em contato@uai21.com sem can_send -> lê mas não envia como shared_account
    dev_user_id = dev_acc["owner_user_id"]
    grant_ro = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts/{contato['id']}/members",
        json={"members": [{"user_id": dev_user_id, "can_send": False, "can_manage": False}]},
        headers=owner_headers,
    )
    assert grant_ro.status_code == 200

    blocked_send = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/send",
        json={
            "send_mode": "shared_account",
            "account_id": contato["id"],
            "to": [{"email": "alguem@externo.com"}],
            "subject": "Teste bloqueio",
            "text_body": "Oi",
        },
        headers=dev_headers,
    )
    assert blocked_send.status_code == 403

    # Concede can_send=True para devuser e owner -> escopo personal/shared/all funciona
    await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts/{contato['id']}/members",
        json={
            "members": [
                {"user_id": dev_user_id, "can_send": True, "can_manage": False},
                {"user_id": owner_user_id, "can_send": True, "can_manage": True},
            ]
        },
        headers=owner_headers,
    )
    personal_only = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "all", "scope": "personal", "folder": "inbox"},
        headers=dev_headers,
    )
    assert personal_only.status_code == 200
    assert personal_only.json()["total"] == 1
    assert personal_only.json()["items"][0]["account_email"] == "devuser@uai21.com"

    shared_only = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "all", "scope": "shared", "folder": "inbox"},
        headers=dev_headers,
    )
    assert shared_only.status_code == 200
    assert shared_only.json()["total"] == 1
    assert shared_only.json()["items"][0]["account_email"] == "contato@uai21.com"

    unified = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "all", "scope": "all", "folder": "inbox"},
        headers=dev_headers,
    )
    assert unified.status_code == 200
    assert unified.json()["total"] == 2

    # Leitura de thread pelo owner (que tem role OWNER no workspace) sanitiza XSS
    th_detail = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/{contato['id']}/th-1",
        headers=owner_headers,
    )
    assert th_detail.status_code == 200
    html_clean = th_detail.json()["messages"][0]["html_body"]
    assert "<script" not in html_clean.lower()
    assert "onclick" not in html_clean.lower()

    # Guardar anexo sob demanda no Hub Arquivos (ARQ-XXXX, module_key="email")
    save_storage = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/messages/em-1/attachments/blob-pdf-1/save-to-storage",
        params={"name": "proposta.pdf", "content_type": "application/pdf", "sender_email": "cliente@empresa.com"},
        headers=owner_headers,
    )
    assert save_storage.status_code == 200
    saved_file = save_storage.json()
    assert saved_file["code"].startswith("ARQ-")

    # Anexar de Arquivos para compor e enviar com assinatura de precedência
    await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/signatures",
        json={
            "account_id": contato["id"],
            "name": "Assinatura Equipe",
            "html_body": "<p>Equipe Contato</p>",
            "text_body": "Equipe Contato",
            "is_default": True,
        },
        headers=owner_headers,
    )
    from_storage = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/attachments/from-storage",
        json={"file_id": saved_file["file_id"]},
        headers=owner_headers,
    )
    assert from_storage.status_code == 200
    uploaded_blob = from_storage.json()

    send_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/send",
        json={
            "send_mode": "shared_account",
            "account_id": contato["id"],
            "to": [{"email": "cliente@empresa.com"}],
            "subject": "Re: Proposta Comercial",
            "html_body": "<p>Segue arquivo.</p>",
            "text_body": "Segue arquivo.",
            "attachments": [uploaded_blob],
            "append_signature": True,
        },
        headers=owner_headers,
    )
    assert send_res.status_code == 200
    assert len(fake_stalwart.sent_calls) == 1
    sent_html = fake_stalwart.sent_calls[0]["email_payload"]["bodyValues"]["html"]["value"]
    assert "Equipe Contato" in sent_html

    # Férias + Pasta Customizada
    vac_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/vacation",
        json={
            "is_enabled": True,
            "from_date": "2026-12-20",
            "to_date": "2026-12-31",
            "subject": "Recesso",
            "text_body": "Retornamos em janeiro.",
        },
        headers=owner_headers,
    )
    assert vac_res.status_code == 200
    assert vac_res.json()["is_enabled"] is True

    mb_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes",
        json={"account_id": contato["id"], "name": "Projetos"},
        headers=owner_headers,
    )
    assert mb_res.status_code == 201
    mb_id = mb_res.json()["id"]
    del_mb = await client.delete(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes/{contato['id']}/{mb_id}",
        headers=owner_headers,
    )
    assert del_mb.status_code == 204

    # Tools MCP nativas
    mcp_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/mcp/execute",
        json={
            "tool_name": "search_emails",
            "arguments": {"account_id": "all", "folder": "inbox", "query": "Proposta"},
        },
        headers=owner_headers,
    )
    assert mcp_res.status_code == 200
    assert mcp_res.json()["is_error"] is False
    assert mcp_res.json()["parsed_json"]["total"] >= 1

    # Pega-Tudo (Catch-All) por domínio + Encaminhamento Sieve (redirect :copy) + anti-loop
    doms_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/domains", headers=owner_headers
    )
    assert doms_res.status_code == 200
    uai_dom_id = doms_res.json()[0]["id"]

    catch_all_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/domains/{uai_dom_id}/catch-all",
        json={"catch_all_address": "contato@uai21.com"},
        headers=owner_headers,
    )
    assert catch_all_res.status_code == 200
    assert catch_all_res.json()["catch_all_address"] == "contato@uai21.com"

    self_loop_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/forwarding",
        json={
            "is_enabled": True,
            "forward_to": ["contato@uai21.com"],
            "keep_copy": True,
            "skip_spam": True,
        },
        headers=owner_headers,
    )
    assert self_loop_res.status_code == 400

    fwd_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/forwarding",
        json={
            "is_enabled": True,
            "forward_to": ["mauricio@redepronta.com"],
            "keep_copy": True,
            "skip_spam": True,
        },
        headers=owner_headers,
    )
    assert fwd_res.status_code == 200
    assert fwd_res.json()["is_enabled"] is True
    assert fwd_res.json()["forward_to"] == ["mauricio@redepronta.com"]
    assert 'redirect :copy "mauricio@redepronta.com"' in fake_stalwart.forwarding["c"]["sieve_script"]

    fwd_get = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/accounts/{contato['id']}/forwarding",
        headers=owner_headers,
    )
    assert fwd_get.status_code == 200
    assert fwd_get.json()["forward_to"] == ["mauricio@redepronta.com"]


@pytest.mark.asyncio
async def test_webmail_not_spam_moves_to_inbox_and_allowlists_sender(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    dev_headers = await _register_and_login(client, "devuser@uai21.com", "Dev User")
    ws = (
        await client.post(
            "/api/v1/workspaces", json={"name": "Mail Spam WS"}, headers=dev_headers
        )
    ).json()
    ws_id = ws["id"]

    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/sync", headers=dev_headers
    )
    assert sync_res.status_code == 200
    accounts_by_email = {a["email_address"]: a for a in sync_res.json()["accounts"]}
    dev_acc = accounts_by_email["devuser@uai21.com"]

    # Mensagem marcada como Spam (Junk) na caixa pessoal
    fake_stalwart.emails["d:em-2"]["mailboxIds"] = {"mb-junk-d": True}

    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/messages/actions",
        json={
            "action": "not_spam",
            "targets": [
                {
                    "account_id": dev_acc["id"],
                    "email_ids": ["em-2"],
                    "sender_emails": ["noreply@parceiro.com"],
                }
            ],
        },
        headers=dev_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["action"] == "not_spam"
    assert body["updated_count"] == 1
    assert body["allowlisted_senders"] == ["noreply@parceiro.com"]

    # Mensagem movida para a Caixa de Entrada (Inbox)
    assert fake_stalwart.emails["d:em-2"]["mailboxIds"] == {"mb-in-d": True}
    # Remetente sincronizado no script Sieve gerenciado
    assert fake_stalwart.forwarding["d"]["allowlist"] == ["noreply@parceiro.com"]

    # Persistência na allowlist do workspace
    rows = [
        r
        for r in (await db_session.scalars(select(WebmailSpamAllowlist))).all()
        if str(r.account_id) == dev_acc["id"]
    ]
    assert [r.sender_email for r in rows] == ["noreply@parceiro.com"]

    # Idempotência: repetir com caixa alta não duplica nem falha
    repeat = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/messages/actions",
        json={
            "action": "not_spam",
            "targets": [
                {
                    "account_id": dev_acc["id"],
                    "email_ids": ["em-2"],
                    "sender_emails": ["Noreply@Parceiro.com"],
                }
            ],
        },
        headers=dev_headers,
    )
    assert repeat.status_code == 200
    assert fake_stalwart.forwarding["d"]["allowlist"] == ["noreply@parceiro.com"]


def test_smtp_password_encryption_roundtrip_and_tamper_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SECRET_KEY", "unit-test-secret-key-for-webmail-smtp")
    token = smtp_client.encrypt_smtp_password("S3nh4SuperSecreta!")
    assert token.startswith("encv1:")
    assert "S3nh4SuperSecreta!" not in token
    assert smtp_client.decrypt_smtp_password(token) == "S3nh4SuperSecreta!"
    assert smtp_client.decrypt_smtp_password(None) is None

    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(AppException):
        smtp_client.decrypt_smtp_password(tampered)


@pytest.mark.asyncio
async def test_webmail_personal_smtp_global_config_send_and_sent_copy(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    smtp_sent_calls: list[dict[str, Any]] = []
    smtp_test_calls: list[dict[str, Any]] = []

    async def fake_test_smtp(**kwargs: Any) -> dict[str, str]:
        smtp_test_calls.append(kwargs)
        return {"message": f"Autenticado em {kwargs['host']}:{kwargs['port']}."}

    async def fake_send_via_smtp(**kwargs: Any) -> dict[str, str]:
        smtp_sent_calls.append(kwargs)
        return {"email_id": "<smtp-msg-1@uai21.com>", "submission_id": "<smtp-msg-1@uai21.com>"}

    monkeypatch.setattr(webmail_service, "test_smtp_connection", fake_test_smtp)
    monkeypatch.setattr(webmail_service, "send_via_smtp", fake_send_via_smtp)

    owner_headers = await _register_and_login(client, "owner_smtp@uai21.com", "Owner SMTP")
    member_headers = await _register_and_login(client, "devuser@uai21.com", "Dev SMTP")

    ws1 = (
        await client.post("/api/v1/workspaces", json={"name": "WS Um"}, headers=owner_headers)
    ).json()
    ws1_id = ws1["id"]

    # Segundo workspace do mesmo devuser (para validar SMTP pessoal global por user_id)
    ws2 = (
        await client.post("/api/v1/workspaces", json={"name": "WS Dois"}, headers=member_headers)
    ).json()
    ws2_id = ws2["id"]

    inv = await client.post(
        f"/api/v1/workspaces/{ws1_id}/invites",
        json={"email": "devuser@uai21.com", "role": "member"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    assert (
        await client.post(
            "/api/v1/workspaces/invites/accept",
            json={"token": inv.json()["token"]},
            headers=member_headers,
        )
    ).status_code == 200

    # Sync para criar a caixa pessoal devuser@uai21.com no WS1
    assert (
        await client.post(f"/api/v1/workspaces/{ws1_id}/webmail/admin/sync", headers=owner_headers)
    ).status_code == 200

    # 1. Envio pessoal sem SMTP configurado -> HTTP 400 WEBMAIL_PERSONAL_SMTP_REQUIRED
    req_err = await client.post(
        f"/api/v1/workspaces/{ws1_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "to": [{"email": "destino@externo.com"}],
            "subject": "Sem SMTP",
            "text_body": "Corpo",
        },
        headers=member_headers,
    )
    assert req_err.status_code == 400
    assert req_err.json()["error"] == "WEBMAIL_PERSONAL_SMTP_REQUIRED"

    # 2. Configura SMTP no WS1 -> from_email é estritamente travado em devuser@uai21.com e senha vai cifrada
    put_res = await client.put(
        f"/api/v1/workspaces/{ws1_id}/webmail/smtp-config",
        json={
            "from_name": "Dev UAI21",
            "smtp_host": "mail.uai21.com",
            "smtp_port": 587,
            "security": "starttls",
            "smtp_username": "devuser@uai21.com",
            "smtp_password": "app-password-123",
            "is_enabled": True,
        },
        headers=member_headers,
    )
    assert put_res.status_code == 200, put_res.text
    cfg_body = put_res.json()
    assert cfg_body["from_email"] == "devuser@uai21.com"
    assert cfg_body["has_password"] is True
    assert cfg_body["is_configured"] is True
    assert "smtp_password" not in cfg_body

    db_cfg = (
        await db_session.scalars(select(WebmailUserSmtpConfig))
    ).first()
    assert db_cfg is not None
    assert db_cfg.smtp_password_encrypted is not None
    assert db_cfg.smtp_password_encrypted.startswith("encv1:")
    assert "app-password-123" not in db_cfg.smtp_password_encrypted

    # 3. Edição sem informar senha preserva a senha cifrada anterior e fica visível globalmente no WS2
    upd_ws2 = await client.put(
        f"/api/v1/workspaces/{ws2_id}/webmail/smtp-config",
        json={
            "from_name": "Dev Global",
            "smtp_host": "smtp.uai21.com",
            "smtp_port": 465,
            "security": "ssl",
            "smtp_username": "devuser@uai21.com",
            "is_enabled": True,
        },
        headers=member_headers,
    )
    assert upd_ws2.status_code == 200
    assert upd_ws2.json()["has_password"] is True
    get_ws1 = await client.get(
        f"/api/v1/workspaces/{ws1_id}/webmail/smtp-config",
        headers=member_headers,
    )
    assert get_ws1.status_code == 200
    assert get_ws1.json()["smtp_host"] == "smtp.uai21.com"
    assert get_ws1.json()["from_email"] == "devuser@uai21.com"

    # 4. Teste de conexão SMTP registra sucesso e força from_email = devuser@uai21.com
    test_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/webmail/smtp-config/test",
        json={"send_test_email": True},
        headers=member_headers,
    )
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True
    assert len(smtp_test_calls) == 1
    assert smtp_test_calls[0]["password"] == "app-password-123"
    assert smtp_test_calls[0]["from_email"] == "devuser@uai21.com"

    # 5. Bloqueia tentativa de falsificar from_email em envio pessoal -> HTTP 403
    spoof_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "from_email": "outro@uai21.com",
            "to": [{"email": "destino@externo.com"}],
            "subject": "Spoof",
            "text_body": "Nope",
        },
        headers=member_headers,
    )
    assert spoof_res.status_code == 403

    # 6. Envio via SMTP pessoal dispara e-mail e grava cópia na pasta Enviados (Sent) do Stalwart pessoal
    send_personal = await client.post(
        f"/api/v1/workspaces/{ws1_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "to": [{"email": "cliente@externo.com"}],
            "subject": "Via SMTP Pessoal",
            "html_body": "<p>Olá pelo SMTP.</p>",
            "text_body": "Olá pelo SMTP.",
        },
        headers=member_headers,
    )
    assert send_personal.status_code == 200, send_personal.text
    assert send_personal.json()["from_email"] == "devuser@uai21.com"
    assert len(smtp_sent_calls) == 1
    assert smtp_sent_calls[0]["host"] == "smtp.uai21.com"
    assert smtp_sent_calls[0]["port"] == 465
    assert smtp_sent_calls[0]["security"] == "ssl"
    assert len(fake_stalwart.stored_sent_calls) == 1
    assert fake_stalwart.stored_sent_calls[0]["mailbox_email"] == "devuser@uai21.com"
    assert fake_stalwart.stored_sent_calls[0]["sent_mailbox_id"] == "mb-sent-d"

    # 7. Delete SMTP Pessoal volta a exigir configuração
    assert (
        await client.delete(
            f"/api/v1/workspaces/{ws1_id}/webmail/smtp-config",
            headers=member_headers,
        )
    ).status_code == 204
    req_err_after = await client.post(
        f"/api/v1/workspaces/{ws1_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "to": [{"email": "destino@externo.com"}],
            "subject": "Sem SMTP de novo",
            "text_body": "Corpo",
        },
        headers=member_headers,
    )
    assert req_err_after.status_code == 400


@pytest.mark.asyncio
async def test_webmail_thread_resolves_inline_cid_and_disposition_images_safely(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resolve cid: e disposition=inline (raster <= 2 MB) embutidos e ocultos de Anexos, bloqueando SVG e > 2 MB."""
    import base64

    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    owner_headers = await _register_and_login(client, "owner_inline@uai21.com", "Owner Inline")
    dev_headers = await _register_and_login(client, "devuser@uai21.com", "Dev Inline")

    ws = (
        await client.post("/api/v1/workspaces", json={"name": "Inline WS"}, headers=owner_headers)
    ).json()
    ws_id = ws["id"]

    inv = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": "devuser@uai21.com", "role": "member"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    assert (
        await client.post(
            "/api/v1/workspaces/invites/accept",
            json={"token": inv.json()["token"]},
            headers=dev_headers,
        )
    ).status_code == 200

    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/sync",
        headers=owner_headers,
    )
    assert sync_res.status_code == 200
    dev_acc = next(
        a for a in sync_res.json()["accounts"] if a["email_address"] == "devuser@uai21.com"
    )

    png_bytes = b"\x89PNG\r\n\x1a\nSIGLOGO"
    jpg_bytes = b"\xff\xd8\xff\xe0APPMAIL_BANNER"
    svg_bytes = b"<svg onload='alert(1)'></svg>"
    big_png_bytes = b"\x89PNG" + (b"A" * 16)

    fake_stalwart.blobs["blob-sig-png"] = (png_bytes, "image/png")
    fake_stalwart.blobs["blob-inline-jpg"] = (jpg_bytes, "image/jpeg")
    fake_stalwart.blobs["blob-evil-svg"] = (svg_bytes, "image/svg+xml")
    fake_stalwart.blobs["blob-huge-png"] = (big_png_bytes, "image/png")
    fake_stalwart.blobs["blob-doc-pdf"] = (b"%PDF-1.4\nCONTRATO", "application/pdf")

    fake_stalwart.emails["d:em-inline"] = {
        "id": "em-inline",
        "threadId": "th-inline",
        "mailboxIds": {"mb-in-d": True},
        "keywords": {},
        "from": [{"name": "Remetente Assinatura", "email": "parceiro@cliente.com"}],
        "to": [{"name": "Dev User", "email": "devuser@uai21.com"}],
        "cc": [],
        "bcc": [],
        "replyTo": [],
        "subject": "Assinatura com imagens inline",
        "preview": "Veja nossa assinatura",
        "receivedAt": "2026-11-23T12:00:00Z",
        "sentAt": "2026-11-23T12:00:00Z",
        "hasAttachment": True,
        "messageId": ["<em-inline@cliente.com>"],
        "references": [],
        "htmlBody": [{"partId": "1", "type": "text/html"}],
        "textBody": [{"partId": "2", "type": "text/plain"}],
        "attachments": [
            {
                "blobId": "blob-sig-png",
                "partId": "3",
                "name": "logo-assinatura.png",
                "type": "image/png",
                "size": len(png_bytes),
                # Sem disposition explícita e com colchetes angulares no cid
                "cid": "<sig-logo@empresa.com>",
            },
            {
                "blobId": "blob-inline-jpg",
                "partId": "4",
                "name": "banner-apple.jpg",
                "type": "image/jpeg",
                "size": len(jpg_bytes),
                "disposition": "inline",
            },
            {
                "blobId": "blob-evil-svg",
                "partId": "5",
                "name": "vetor.svg",
                "type": "image/svg+xml",
                "size": len(svg_bytes),
                "disposition": "inline",
                "cid": "evil-svg",
            },
            {
                "blobId": "blob-huge-png",
                "partId": "6",
                "name": "foto-enorme.png",
                "type": "image/png",
                "size": 3 * 1024 * 1024,
                "disposition": "inline",
            },
            {
                "blobId": "blob-doc-pdf",
                "partId": "7",
                "name": "proposta.pdf",
                "type": "application/pdf",
                "size": 17,
                "disposition": "attachment",
            },
        ],
        "bodyValues": {
            "1": {
                "value": (
                    "<p>Atenciosamente,</p>"
                    '<img src="cid:sig-logo@empresa.com" alt="Logo" />'
                    '<img src="cid:evil-svg" alt="SVG" />'
                )
            },
            "2": {"value": "Atenciosamente,"},
        },
    }

    detail_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/{dev_acc['id']}/th-inline",
        headers=dev_headers,
    )
    assert detail_res.status_code == 200, detail_res.text
    msg = detail_res.json()["messages"][0]

    expected_png_uri = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"
    expected_jpg_uri = f"data:image/jpeg;base64,{base64.b64encode(jpg_bytes).decode('ascii')}"

    assert expected_png_uri in msg["html_body"]
    assert "cid:sig-logo@empresa.com" not in msg["html_body"]
    assert expected_jpg_uri in msg["html_body"]
    assert "sf-inline-images" in msg["html_body"]
    assert "data:image/svg+xml" not in msg["html_body"]
    assert base64.b64encode(big_png_bytes).decode("ascii") not in msg["html_body"]

    by_name = {att["name"]: att for att in msg["attachments"]}
    assert by_name["logo-assinatura.png"]["is_inline"] is True
    assert by_name["banner-apple.jpg"]["is_inline"] is True
    assert by_name["vetor.svg"]["is_inline"] is False
    assert by_name["foto-enorme.png"]["is_inline"] is False
    assert by_name["proposta.pdf"]["is_inline"] is False


@pytest.mark.asyncio
async def test_webmail_friendly_slugs_collision_folders_and_lookup(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)
    monkeypatch.setattr(settings, "STALWART_ADMIN_USER", "admin")
    monkeypatch.setattr(settings, "STALWART_ADMIN_PASSWORD", "secret")

    owner_headers = await _register_and_login(client, "owner_slug@uai21.com", "Owner Slug")
    dev_headers = await _register_and_login(client, "devuser@uai21.com", "Dev User Slug")

    ws = (
        await client.post("/api/v1/workspaces", json={"name": "Slug Mail WS"}, headers=owner_headers)
    ).json()
    ws_id = ws["id"]

    inv = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": "devuser@uai21.com", "role": "member"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    assert (
        await client.post(
            "/api/v1/workspaces/invites/accept",
            json={"token": inv.json()["token"]},
            headers=dev_headers,
        )
    ).status_code == 200

    # Sync inicial gera slugs curtos pela parte local (contato e devuser)
    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/sync",
        headers=owner_headers,
    )
    assert sync_res.status_code == 200, sync_res.text
    by_email = {a["email_address"]: a for a in sync_res.json()["accounts"]}
    assert by_email["contato@uai21.com"]["slug"] == "contato"
    assert by_email["devuser@uai21.com"]["slug"] == "devuser"
    dev_acc = by_email["devuser@uai21.com"]

    # Segundo domínio + colisão da mesma parte local "contato" -> desambiguação com domínio
    dom2_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/domains",
        json={"domain_name": "redepronta.com", "description": "Rede Pronta"},
        headers=owner_headers,
    )
    assert dom2_res.status_code == 201, dom2_res.text
    dom2_id = dom2_res.json()["id"]

    mauricio_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts",
        json={
            "domain_id": dom2_id,
            "local_part": "mauricio",
            "display_name": "Mauricio RedePronta",
            "account_type": "shared",
        },
        headers=owner_headers,
    )
    assert mauricio_res.status_code == 201, mauricio_res.text
    assert mauricio_res.json()["slug"] == "mauricio"

    contato_col_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts",
        json={
            "domain_id": dom2_id,
            "local_part": "contato",
            "display_name": "Contato RedePronta",
            "account_type": "shared",
        },
        headers=owner_headers,
    )
    assert contato_col_res.status_code == 201, contato_col_res.text
    assert contato_col_res.json()["slug"] == "contato-redepronta-com"

    # Lookup por slug e por UUID legado em threads, mailboxes e thread detail
    threads_by_slug = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "devuser", "scope": "personal", "folder": "inbox"},
        headers=dev_headers,
    )
    threads_by_uuid = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": dev_acc["id"], "scope": "personal", "folder": "inbox"},
        headers=dev_headers,
    )
    assert threads_by_slug.status_code == 200
    assert threads_by_uuid.status_code == 200
    assert threads_by_slug.json()["total"] == 1
    assert threads_by_uuid.json()["items"][0]["thread_id"] == "th-2"

    mboxes_by_slug = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes",
        params={"account_id": "devuser"},
        headers=dev_headers,
    )
    assert mboxes_by_slug.status_code == 200
    assert any(m["role"] == "inbox" and m["account_slug"] == "devuser" for m in mboxes_by_slug.json())

    detail_by_slug = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/devuser/th-2",
        headers=dev_headers,
    )
    assert detail_by_slug.status_code == 200
    assert detail_by_slug.json()["subject"] == "Alerta Técnico"

    # Pastas JMAP customizadas: colisão, exposição em /state, filtro custom:<slug|id>, rename e delete
    mb1_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes",
        json={"account_id": dev_acc["id"], "name": "Notas Fiscais"},
        headers=dev_headers,
    )
    assert mb1_res.status_code == 201, mb1_res.text
    mb1 = mb1_res.json()
    assert mb1["slug"] == "notas-fiscais"
    assert mb1["account_slug"] == "devuser"

    mb2_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes",
        json={"account_id": dev_acc["id"], "name": "Notas Fiscais"},
        headers=dev_headers,
    )
    assert mb2_res.status_code == 201, mb2_res.text
    mb2 = mb2_res.json()
    assert mb2["slug"] == "notas-fiscais-2"
    assert mb2["account_slug"] == "devuser"

    state_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/state",
        headers=dev_headers,
    )
    assert state_res.status_code == 200
    custom_slugs = {m["id"]: (m["slug"], m["account_slug"]) for m in state_res.json()["custom_mailboxes"]}
    assert custom_slugs[mb1["id"]] == ("notas-fiscais", "devuser")
    assert custom_slugs[mb2["id"]] == ("notas-fiscais-2", "devuser")

    fake_stalwart.emails["d:em-nf"] = {
        "id": "em-nf",
        "threadId": "th-nf",
        "mailboxIds": {mb1["id"]: True},
        "keywords": {},
        "from": [{"name": "Fiscal", "email": "nf@fornecedor.com"}],
        "to": [{"name": "Dev User", "email": "devuser@uai21.com"}],
        "cc": [],
        "bcc": [],
        "replyTo": [],
        "subject": "Nota Fiscal #901",
        "preview": "Segue DANFE",
        "receivedAt": "2026-11-24T10:00:00Z",
        "sentAt": "2026-11-24T10:00:00Z",
        "hasAttachment": False,
        "messageId": ["<nf-901@fornecedor.com>"],
        "references": [],
        "htmlBody": [],
        "textBody": [{"partId": "2", "type": "text/plain"}],
        "attachments": [],
        "bodyValues": {"2": {"value": "Segue DANFE"}},
    }

    by_folder_slug = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "devuser", "scope": "personal", "folder": "custom:notas-fiscais"},
        headers=dev_headers,
    )
    by_folder_id = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": dev_acc["id"], "scope": "personal", "folder": f"custom:{mb1['id']}"},
        headers=dev_headers,
    )
    assert by_folder_slug.status_code == 200
    assert by_folder_id.status_code == 200
    assert [it["thread_id"] for it in by_folder_slug.json()["items"]] == ["th-nf"]
    assert [it["thread_id"] for it in by_folder_id.json()["items"]] == ["th-nf"]

    del_res = await client.delete(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes/devuser/notas-fiscais-2",
        headers=dev_headers,
    )
    assert del_res.status_code == 204

    state_after_delete = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/state",
        headers=dev_headers,
    )
    remaining_ids = {m["id"] for m in state_after_delete.json()["custom_mailboxes"]}
    assert mb2["id"] not in remaining_ids
    assert mb1["id"] in remaining_ids

    rename_res = await client.patch(
        f"/api/v1/workspaces/{ws_id}/webmail/mailboxes/devuser/notas-fiscais",
        json={"name": "Contratos 2026"},
        headers=dev_headers,
    )
    assert rename_res.status_code == 204

    state_after_rename = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/state",
        headers=dev_headers,
    )
    renamed_mb = next(
        m for m in state_after_rename.json()["custom_mailboxes"] if m["id"] == mb1["id"]
    )
    assert renamed_mb["name"] == "Contratos 2026"
    assert renamed_mb["slug"] == "contratos-2026"


@pytest.mark.asyncio
async def test_webmail_personal_smtp_allowed_from_emails_preset_and_anti_spoofing(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida allowed_from_emails (user.email + conta pessoal + alias), local_smtp_preset e anti-spoofing."""
    import uuid

    from src.slices.webmail.models import WebmailAccount

    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    smtp_sent_calls: list[dict[str, Any]] = []
    smtp_test_calls: list[dict[str, Any]] = []

    async def fake_test_smtp(**kwargs: Any) -> dict[str, str]:
        smtp_test_calls.append(kwargs)
        return {"message": f"Autenticado em {kwargs['host']}:{kwargs['port']}."}

    async def fake_send_via_smtp(**kwargs: Any) -> dict[str, str]:
        smtp_sent_calls.append(kwargs)
        return {"email_id": "<smtp-pers-1@uai21.com>", "submission_id": "<smtp-pers-1@uai21.com>"}

    monkeypatch.setattr(webmail_service, "test_smtp_connection", fake_test_smtp)
    monkeypatch.setattr(webmail_service, "send_via_smtp", fake_send_via_smtp)

    headers = await _register_and_login(client, "operador_ext@redepronta.com", "Operador Externo")
    ws = (
        await client.post("/api/v1/workspaces", json={"name": "Preset Mail WS"}, headers=headers)
    ).json()
    ws_id = ws["id"]

    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    user_id = uuid.UUID(me_res.json()["id"])

    # Cria domínio + conta pessoal de outro domínio vinculada por owner_user_id + alias
    dom_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/domains",
        json={"domain_name": "uai21.com", "description": "UAI21"},
        headers=headers,
    )
    assert dom_res.status_code == 201
    personal_acc = WebmailAccount(
        workspace_id=uuid.UUID(ws_id),
        domain_id=uuid.UUID(dom_res.json()["id"]),
        email_address="mauricio@uai21.com",
        slug="mauricio-uai21",
        display_name="Mauricio UAI21",
        stalwart_account_id="p-uai21",
        account_type="personal",
        owner_user_id=user_id,
        aliases_json=["diretoria@uai21.com"],
        is_active=True,
    )
    db_session.add(personal_acc)
    await db_session.commit()

    # 1. GET /smtp-config expõe allowed_from_emails e local_smtp_preset mail.<domínio>:465 ssl
    cfg_get = await client.get(f"/api/v1/workspaces/{ws_id}/webmail/smtp-config", headers=headers)
    assert cfg_get.status_code == 200, cfg_get.text
    body = cfg_get.json()
    assert body["allowed_from_emails"] == [
        "operador_ext@redepronta.com",
        "mauricio@uai21.com",
        "diretoria@uai21.com",
    ]
    assert body["local_smtp_preset"] == {
        "from_email": "mauricio@uai21.com",
        "smtp_host": "mail.uai21.com",
        "smtp_port": 465,
        "security": "ssl",
        "smtp_username": "mauricio@uai21.com",
    }

    # 2. PUT rejeita remetente de terceiro -> HTTP 403
    bad_put = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/smtp-config",
        json={
            "from_email": "intruso@terceiro.com",
            "smtp_host": "mail.uai21.com",
            "smtp_port": 465,
            "security": "ssl",
            "smtp_username": "mauricio@uai21.com",
            "smtp_password": "secret-pass",
            "is_enabled": True,
        },
        headers=headers,
    )
    assert bad_put.status_code == 403

    # 3. PUT e /test aceitam from_email da conta pessoal vinculada e persistência funciona
    ok_put = await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/smtp-config",
        json={
            "from_email": "mauricio@uai21.com",
            "from_name": "Mauricio UAI21",
            "smtp_host": "mail.uai21.com",
            "smtp_port": 465,
            "security": "ssl",
            "smtp_username": "mauricio@uai21.com",
            "smtp_password": "secret-pass",
            "is_enabled": True,
        },
        headers=headers,
    )
    assert ok_put.status_code == 200, ok_put.text
    assert ok_put.json()["from_email"] == "mauricio@uai21.com"

    bad_test = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/smtp-config/test",
        json={"send_test_email": True, "from_email": "intruso@terceiro.com"},
        headers=headers,
    )
    assert bad_test.status_code == 403

    ok_test = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/smtp-config/test",
        json={"send_test_email": True, "from_email": "diretoria@uai21.com"},
        headers=headers,
    )
    assert ok_test.status_code == 200
    assert smtp_test_calls[-1]["from_email"] == "diretoria@uai21.com"

    # 4. POST /send rejeita spoofing com 403 e envia usando from_email salvo + copia em Sent
    spoof_send = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "from_email": "intruso@terceiro.com",
            "to": [{"email": "cliente@externo.com"}],
            "subject": "Spoof",
            "text_body": "Corpo",
        },
        headers=headers,
    )
    assert spoof_send.status_code == 403

    ok_send = await client.post(
        f"/api/v1/workspaces/{ws_id}/webmail/send",
        json={
            "send_mode": "personal_smtp",
            "to": [{"email": "cliente@externo.com"}],
            "subject": "Comercial",
            "text_body": "Olá!",
        },
        headers=headers,
    )
    assert ok_send.status_code == 200, ok_send.text
    assert ok_send.json()["from_email"] == "mauricio@uai21.com"
    assert smtp_sent_calls[-1]["from_email"] == "mauricio@uai21.com"
    assert fake_stalwart.stored_sent_calls[-1]["mailbox_email"] == "mauricio@uai21.com"


async def test_webmail_contacts_listing_and_cross_account_history(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lista contatos de Pessoas com e-mail e consulta histórico cruzado entre contas e pastas (E3L-EKP)."""
    fake_stalwart = FakeStalwartClient()
    monkeypatch.setattr(webmail_service, "get_stalwart_client", lambda: fake_stalwart)

    owner_headers = await _register_and_login(client, "owner_ct@uai21.com", "Owner Contatos")
    dev_headers = await _register_and_login(client, "devuser@uai21.com", "Dev Contatos")

    ws = (
        await client.post("/api/v1/workspaces", json={"name": "WS Webmail Contatos"}, headers=owner_headers)
    ).json()
    ws_id = ws["id"]

    inv = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": "devuser@uai21.com", "role": "member"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    assert (
        await client.post(
            "/api/v1/workspaces/invites/accept",
            json={"token": inv.json()["token"]},
            headers=dev_headers,
        )
    ).status_code == 200

    # Sync para criar a conta compartilhada contato@uai21.com e a conta pessoal devuser@uai21.com
    sync_res = await client.post(f"/api/v1/workspaces/{ws_id}/webmail/admin/sync", headers=owner_headers)
    assert sync_res.status_code == 200
    accounts = sync_res.json()["accounts"]
    contato_acc = next(a for a in accounts if a["email_address"] == "contato@uai21.com")
    dev_acc = next(a for a in accounts if a["email_address"] == "devuser@uai21.com")

    # Cria 3 pessoas: 1 PF com e-mail (cliente@empresa.com), 1 PJ com e-mail, 1 PF sem e-mail
    p_joana = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Joana Silva",
            "person_type": "PF",
            "ct_main_email": "cliente@empresa.com",
            "ct_mobile_phone": "34999990001",
            "addr_city": "Uberlândia",
            "addr_state": "MG",
        },
        headers=owner_headers,
    )
    assert p_joana.status_code in (200, 201), p_joana.text
    joana_slug = p_joana.json()["slug"]

    p_acme = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Acme Corp",
            "person_type": "PJ",
            "ct_main_email": "contato@acme.com",
        },
        headers=owner_headers,
    )
    assert p_acme.status_code in (200, 201), p_acme.text

    p_no_email = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Sem Email",
            "person_type": "PF",
            "ct_main_email": "",
        },
        headers=owner_headers,
    )
    assert p_no_email.status_code in (200, 201), p_no_email.text
    no_email_slug = p_no_email.json()["slug"]

    # Adiciona e-mails adicionais em FakeStalwartClient across accounts & folders (sent, junk, trash)
    fake_stalwart.mailboxes["c"].append({"id": "mb-spam-c", "name": "Junk Mail", "role": "junk"})
    fake_stalwart.emails["c:em-spam-joana"] = {
        "id": "em-spam-joana",
        "threadId": "th-spam-joana",
        "mailboxIds": {"mb-spam-c": True},
        "keywords": {},
        "from": [{"name": "Joana", "email": "cliente@empresa.com"}],
        "to": [{"name": "Contato", "email": "contato@uai21.com"}],
        "cc": [],
        "bcc": [],
        "replyTo": [],
        "subject": "Cupom suspeito",
        "preview": "Spam vindo da Joana",
        "receivedAt": "2026-11-20T18:30:00Z",
        "sentAt": "2026-11-20T18:30:00Z",
        "hasAttachment": False,
        "messageId": ["<spam-j@empresa.com>"],
        "references": [],
        "htmlBody": [],
        "textBody": [{"partId": "1", "type": "text/plain"}],
        "attachments": [],
        "bodyValues": {"1": {"value": "Conteúdo spam"}},
    }
    fake_stalwart.emails["c:em-cc-joana"] = {
        "id": "em-cc-joana",
        "threadId": "th-cc-joana",
        "mailboxIds": {"mb-sent-c": True},
        "keywords": {"$seen": True},
        "from": [{"name": "Contato", "email": "contato@uai21.com"}],
        "to": [{"name": "Diretor", "email": "diretor@parceiro.com"}],
        "cc": [{"name": "Joana", "email": "cliente@empresa.com"}],
        "bcc": [],
        "replyTo": [],
        "subject": "Contrato aprovado CC",
        "preview": "Copiando Joana",
        "receivedAt": "2026-11-20T18:45:00Z",
        "sentAt": "2026-11-20T18:45:00Z",
        "hasAttachment": False,
        "messageId": ["<cc-j@uai21.com>"],
        "references": [],
        "htmlBody": [],
        "textBody": [{"partId": "1", "type": "text/plain"}],
        "attachments": [],
        "bodyValues": {"1": {"value": "Copiado"}},
    }
    fake_stalwart.mailboxes["d"].append({"id": "mb-trash-d", "name": "Deleted Items", "role": "trash"})
    fake_stalwart.emails["d:em-dev-to-joana"] = {
        "id": "em-dev-to-joana",
        "threadId": "th-dev-to-joana",
        "mailboxIds": {"mb-trash-d": True},
        "keywords": {"$seen": True},
        "from": [{"name": "Dev User", "email": "devuser@uai21.com"}],
        "to": [{"name": "Joana", "email": "cliente@empresa.com"}],
        "cc": [],
        "bcc": [],
        "replyTo": [],
        "subject": "Anexo pessoal enviado",
        "preview": "Arquivo enviado pela conta pessoal",
        "receivedAt": "2026-11-20T19:00:00Z",
        "sentAt": "2026-11-20T19:00:00Z",
        "hasAttachment": True,
        "messageId": ["<dev-j@uai21.com>"],
        "references": [],
        "htmlBody": [],
        "textBody": [{"partId": "1", "type": "text/plain"}],
        "attachments": [],
        "bodyValues": {"1": {"value": "Segue anexo"}},
    }

    # 1. Listagem de contatos filtra apenas pessoas com ct_main_email preenchido (exclui Sem Email)
    ct_list = await client.get(f"/api/v1/workspaces/{ws_id}/webmail/contacts", headers=dev_headers)
    assert ct_list.status_code == 200, ct_list.text
    ct_body = ct_list.json()
    slugs = [item["slug"] for item in ct_body["items"]]
    assert ct_body["total"] == len(ct_body["items"]) >= 2
    assert p_acme.json()["slug"] in slugs
    assert joana_slug in slugs
    assert no_email_slug not in slugs
    assert slugs == sorted(slugs) or [item["name"] for item in ct_body["items"]] == sorted(
        item["name"] for item in ct_body["items"]
    )

    pj_only = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts?person_type=PJ&q=acme",
        headers=dev_headers,
    )
    assert pj_only.status_code == 200
    assert pj_only.json()["total"] == 1
    assert pj_only.json()["items"][0]["email"] == "contato@acme.com"

    # 2. Contato individual por slug + 404 para pessoa sem e-mail
    ct_joana = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{joana_slug}",
        headers=dev_headers,
    )
    assert ct_joana.status_code == 200
    assert ct_joana.json()["email"] == "cliente@empresa.com"

    ct_missing = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{no_email_slug}",
        headers=dev_headers,
    )
    assert ct_missing.status_code == 404

    # 3. Histórico completo (direction=all): cruza contato@ + devuser@, incluindo Spam e Lixeira
    hist_all = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{joana_slug}/threads",
        headers=dev_headers,
    )
    assert hist_all.status_code == 200, hist_all.text
    all_items = hist_all.json()["items"]
    assert {item["thread_id"] for item in all_items} == {
        "th-1",
        "th-spam-joana",
        "th-cc-joana",
        "th-dev-to-joana",
    }
    spam_item = next(item for item in all_items if item["thread_id"] == "th-spam-joana")
    assert spam_item["folder_roles"] == ["junk"]
    assert spam_item["sender_person_slug"] == joana_slug
    trash_item = next(item for item in all_items if item["thread_id"] == "th-dev-to-joana")
    assert trash_item["folder_roles"] == ["trash"]
    assert trash_item["account_email"] == "devuser@uai21.com"

    # 4. Direção received vs sent (inclui CC)
    hist_rec = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{joana_slug}/threads?direction=received",
        headers=dev_headers,
    )
    assert hist_rec.status_code == 200
    assert {item["thread_id"] for item in hist_rec.json()["items"]} == {"th-1", "th-spam-joana"}

    hist_sent = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{joana_slug}/threads?direction=sent",
        headers=dev_headers,
    )
    assert hist_sent.status_code == 200
    assert {item["thread_id"] for item in hist_sent.json()["items"]} == {"th-cc-joana", "th-dev-to-joana"}

    # 5. Filtro por account_id, has_attachment e q
    hist_dev_att = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/contacts/{joana_slug}/threads"
        f"?account_id={dev_acc['id']}&has_attachment=true&q=pessoal",
        headers=dev_headers,
    )
    assert hist_dev_att.status_code == 200
    assert [item["thread_id"] for item in hist_dev_att.json()["items"]] == ["th-dev-to-joana"]

    # 6. GET /webmail/threads e detalhe também expõem sender_person_slug e folder_roles
    inbox_threads = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads?account_id={contato_acc['id']}&folder=inbox",
        headers=dev_headers,
    )
    assert inbox_threads.status_code == 200
    th1 = next(item for item in inbox_threads.json()["items"] if item["thread_id"] == "th-1")
    assert th1["sender_person_slug"] == joana_slug
    assert th1["folder_roles"] == ["inbox"]

    th1_detail = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/{contato_acc['id']}/th-1",
        headers=dev_headers,
    )
    assert th1_detail.status_code == 200
    assert th1_detail.json()["messages"][0]["sender_person_slug"] == joana_slug
