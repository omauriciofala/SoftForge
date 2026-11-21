"""Testes automatizados da fatia `webmail` (App E-mail — Stalwart JMAP)."""
# ruff: noqa: ARG002

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from src.slices.webmail import service as webmail_service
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
        conds = filter_obj.get("conditions") if "conditions" in filter_obj else [filter_obj]
        filtered: list[dict[str, Any]] = []
        for em in matching:
            ok = True
            for cond in conds or []:
                if "inMailbox" in cond and cond["inMailbox"] not in em.get("mailboxIds", {}):
                    ok = False
                if "notInMailbox" in cond and cond["notInMailbox"] in em.get("mailboxIds", {}):
                    ok = False
                if "hasKeyword" in cond and not em.get("keywords", {}).get(cond["hasKeyword"]):
                    ok = False
                if "notKeyword" in cond and em.get("keywords", {}).get(cond["notKeyword"]):
                    ok = False
                if "hasAttachment" in cond and not em.get("hasAttachment"):
                    ok = False
                if (
                    "text" in cond
                    and cond["text"].lower()
                    not in (em.get("subject", "") + " " + em.get("preview", "")).lower()
                ):
                    ok = False
            if ok:
                filtered.append(em)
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
        state = {
            "is_enabled": bool(is_enabled),
            "forward_to": parsed["forward_to"],
            "keep_copy": parsed["keep_copy"],
            "skip_spam": parsed["skip_spam"],
            "sieve_script": script,
        }
        self.forwarding[stalwart_account_id] = state
        return {k: v for k, v in state.items() if k != "sieve_script"}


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

    blocked_thread = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads/{contato['id']}/th-1",
        headers=dev_headers,
    )
    assert blocked_thread.status_code == 403

    # Concede acesso a devuser em contato@uai21.com sem can_send -> lê mas não envia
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
            "account_id": contato["id"],
            "to": [{"email": "alguem@externo.com"}],
            "subject": "Teste bloqueio",
            "text_body": "Oi",
        },
        headers=dev_headers,
    )
    assert blocked_send.status_code == 403

    # Concede can_send=True -> Unified Inbox mostra ambas as caixas
    await client.put(
        f"/api/v1/workspaces/{ws_id}/webmail/admin/accounts/{contato['id']}/members",
        json={"members": [{"user_id": dev_user_id, "can_send": True, "can_manage": False}]},
        headers=owner_headers,
    )
    unified = await client.get(
        f"/api/v1/workspaces/{ws_id}/webmail/threads",
        params={"account_id": "all", "folder": "inbox"},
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
