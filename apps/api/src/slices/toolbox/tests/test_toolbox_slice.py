"""Testes automatizados da fatia `toolbox` (App ToolBox — Importador Web de E-mails)."""
# ruff: noqa: ARG002

from __future__ import annotations

import imaplib
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.toolbox import crypto as toolbox_crypto
from src.slices.toolbox import oauth_google
from src.slices.toolbox import service as toolbox_service
from src.slices.toolbox.connectors import FetchedEmail
from src.slices.toolbox.connectors.gmail_api import _gmail_get_with_retry
from src.slices.toolbox.connectors.imap_connector import (
    decode_imap_utf7,
    imap_flags_to_jmap_keywords,
    imap_internaldate_to_iso,
    normalize_imap_password,
    parse_gmail_labels,
)
from src.slices.toolbox.models import ToolboxMailConnection
from src.slices.toolbox.schemas import ToolboxFolderInfo
from src.slices.webmail.models import WebmailAccount
from src.slices.webmail.stalwart_client import StalwartClient


class FakeImportStalwartClient:
    """Simula Stalwart JMAP (Mailbox/get, Mailbox/set e Email/import) em memória."""

    def __init__(self) -> None:
        self.mailboxes: list[dict[str, Any]] = [
            {"id": "mb-inbox", "name": "Inbox", "role": "inbox", "parentId": None},
            {"id": "mb-sent", "name": "Sent", "role": "sent", "parentId": None},
            {"id": "mb-drafts", "name": "Drafts", "role": "drafts", "parentId": None},
        ]
        self.imported: list[dict[str, Any]] = []
        self.fail_keys: set[str] = set()
        self.rate_limit_keys: set[str] = set()
        self.existing_by_mid: dict[str, dict[str, Any]] = {}
        self.updated_emails: list[dict[str, Any]] = []

    async def get_session(self, mailbox_email: str) -> dict[str, Any]:
        return {"account_id": "acc-stalwart-1", "state": "s1", "username": mailbox_email}

    async def list_mailboxes(
        self, mailbox_email: str, stalwart_account_id: str
    ) -> list[dict[str, Any]]:
        return list(self.mailboxes)

    async def create_mailbox(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        name: str,
        parent_id: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        new_id = f"mb-{len(self.mailboxes) + 1}"
        entry = {"id": new_id, "name": name, "parentId": parent_id, "role": role}
        self.mailboxes.append(entry)
        return entry

    async def find_email_by_message_id(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        message_id_header: str | None,
        *,
        received_at: str | None = None,
        subject: str | None = None,
    ) -> dict[str, Any] | None:
        clean_mid = (message_id_header or "").strip().strip("<>").strip()
        return self.existing_by_mid.get(clean_mid)

    async def update_emails(
        self,
        mailbox_email: str,
        stalwart_account_id: str,
        updates: dict[str, dict[str, Any]] | None = None,
        destroy: list[str] | None = None,
    ) -> int:
        self.updated_emails.append({"updates": updates or {}, "destroy": destroy or []})
        return len(updates or {}) + len(destroy or [])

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
        raw_text = raw_rfc822.decode("utf-8", errors="ignore")
        for key in self.rate_limit_keys:
            if key in raw_text:
                raise AppException(
                    "Limite temporário de upload atingido no Stalwart (HTTP 429) ao enviar da mensagem RFC822.",
                    status_code=429,
                    code="STALWART_RATE_LIMITED",
                    details={"retry_after": 60},
                )
        for key in self.fail_keys:
            if key in raw_text:
                raise AppException("Mensagem inválida simulada.", status_code=422)
        eid = f"em-{len(self.imported) + 1}"
        self.imported.append(
            {
                "id": eid,
                "mailbox_email": mailbox_email,
                "mailbox_ids": mailbox_ids,
                "keywords": keywords or {},
                "received_at": received_at,
                "size": len(raw_rfc822),
            }
        )
        return {"id": eid, "blobId": f"blob-{eid}", "threadId": f"th-{eid}", "size": len(raw_rfc822)}


async def _register_and_login(
    client: AsyncClient,
    email: str,
    full_name: str,
    *,
    create_workspace: bool = False,
) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    assert reg.status_code in (200, 201), reg.text
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ws_id = ""
    if create_workspace:
        ws_resp = await client.post(
            "/api/v1/workspaces",
            headers=headers,
            json={"name": f"WS {full_name}"},
        )
        assert ws_resp.status_code in (200, 201), ws_resp.text
        ws_id = ws_resp.json()["id"]
    return headers, ws_id


def test_toolbox_crypto_roundtrip_and_oauth_state() -> None:
    secret = toolbox_crypto.encrypt_secret("SenhaSuperSecreta123!")
    assert secret.startswith("encv1:")
    assert "SenhaSuperSecreta" not in secret
    assert toolbox_crypto.decrypt_secret(secret) == "SenhaSuperSecreta123!"

    tampered = secret[:-2] + ("AA" if not secret.endswith("AA") else "BB")
    with pytest.raises(AppException):
        toolbox_crypto.decrypt_secret(tampered)

    state = toolbox_crypto.sign_oauth_state({"workspace_id": "ws-1", "user_id": "u-1"})
    decoded = toolbox_crypto.verify_oauth_state(state)
    assert decoded["workspace_id"] == "ws-1"

    with pytest.raises(AppException):
        toolbox_crypto.verify_oauth_state(state + "x")


def test_imap_helpers_utf7_labels_flags_and_dates() -> None:
    assert decode_imap_utf7("Finan&AOc-as") == "Finanças"
    assert decode_imap_utf7("P&-D/Urgente") == "P&D/Urgente"

    labels = parse_gmail_labels(r'\\Inbox \\Starred "Clientes/ACME Sul" "Finan&AOc-as"')
    assert "\\Inbox" in labels
    assert "\\Starred" in labels
    assert "Clientes/ACME Sul" in labels
    assert "Finanças" in labels

    kw = imap_flags_to_jmap_keywords({"\\Seen", "\\Flagged", "$Forwarded"})
    assert kw == {"$seen": True, "$flagged": True, "$forwarded": True}

    iso_dt = imap_internaldate_to_iso(b"08-Dec-2026 12:34:56 +0000")
    assert iso_dt == "2026-12-08T12:34:56Z"


@pytest.mark.asyncio
async def test_stalwart_client_import_email_success_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sc = StalwartClient(base_url="http://127.0.0.1:18080", admin_user="admin", admin_password="pw")

    async def _fake_upload(
        mailbox_email: str,
        stalwart_account_id: str,
        data: bytes,
        content_type: str,
        *,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        return {"blobId": "blob-123"}

    async def _fake_jmap_ok(
        using: list[str], method_calls: list[list[Any]], mailbox_email: str | None = None
    ) -> dict[str, Any]:
        return {
            "methodResponses": [
                [
                    "Email/import",
                    {
                        "created": {
                            "imp0": {
                                "id": "email-1",
                                "blobId": "blob-123",
                                "threadId": "th-1",
                                "size": 120,
                            }
                        }
                    },
                    "0",
                ]
            ]
        }

    monkeypatch.setattr(sc, "upload_blob", _fake_upload)
    monkeypatch.setattr(sc, "jmap_call", _fake_jmap_ok)

    res = await sc.import_email(
        mailbox_email="destino@empresa.com",
        stalwart_account_id="acc-1",
        raw_rfc822=b"Subject: Teste\r\n\r\nOla",
        mailbox_ids=["mb-inbox"],
        keywords={"$seen": True},
        received_at="2026-12-08T10:00:00Z",
    )
    assert res["id"] == "email-1"

    for jmap_err, expected_status in [
        ("tooLarge", 413),
        ("overQuota", 507),
        ("invalidEmail", 422),
    ]:

        async def _fake_jmap_err(
            using: list[str],
            method_calls: list[list[Any]],
            mailbox_email: str | None = None,
            err_kind: str = jmap_err,
        ) -> dict[str, Any]:
            return {
                "methodResponses": [
                    ["Email/import", {"notCreated": {"imp0": {"type": err_kind}}}, "0"]
                ]
            }

        monkeypatch.setattr(sc, "jmap_call", _fake_jmap_err)
        with pytest.raises(AppException) as exc_info:
            await sc.import_email(
                mailbox_email="destino@empresa.com",
                stalwart_account_id="acc-1",
                raw_rfc822=b"Subject: Erro\r\n\r\nCorpo",
                mailbox_ids=["mb-inbox"],
            )
        assert exc_info.value.status_code == expected_status


@pytest.mark.asyncio
async def test_toolbox_rbac_connections_oauth_and_job_lifecycle(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_headers, ws_id = await _register_and_login(
        client,
        f"owner.toolbox.{uuid.uuid4().hex[:6]}@softforge.com",
        "Owner ToolBox",
        create_workspace=True,
    )
    member_email = f"member.toolbox.{uuid.uuid4().hex[:6]}@softforge.com"
    member_headers, _ = await _register_and_login(
        client, member_email, "Member ToolBox", create_workspace=False
    )

    # Convida membro comum para validar bloqueio RBAC (owner/admin apenas)
    invite = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=owner_headers,
        json={"email": member_email, "role": "member"},
    )
    assert invite.status_code in (200, 201), invite.text

    denied = await client.get(f"/api/v1/workspaces/{ws_id}/toolbox/jobs", headers=member_headers)
    assert denied.status_code == 403

    # Mock do conector IMAP
    async def _fake_test_imap(**kwargs: Any) -> tuple[list[ToolboxFolderInfo], int, bool]:
        return (
            [
                ToolboxFolderInfo(id="INBOX", name="Entrada", role="inbox", messages_total=2),
                ToolboxFolderInfo(id="Clientes/ACME", name="Clientes/ACME", role=None, messages_total=1),
            ],
            3,
            True,
        )

    monkeypatch.setattr(toolbox_service, "test_and_list_imap_folders", _fake_test_imap)

    # Cria conexão IMAP com senha cifrada
    conn_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/connections/imap",
        headers=owner_headers,
        json={
            "name": "Google Workspace Origem",
            "provider": "gmail_imap",
            "source_email": "origem@empresa.com",
            "password": "app-password-secreta",
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "imap_security": "ssl",
            "test_on_create": True,
        },
    )
    assert conn_resp.status_code == 201, conn_resp.text
    conn_data = conn_resp.json()
    assert conn_data["has_credentials"] is True
    assert "app-password-secreta" not in str(conn_data)

    db_conn = (
        await db_session.scalars(
            select(ToolboxMailConnection).where(ToolboxMailConnection.id == uuid.UUID(conn_data["id"]))
        )
    ).first()
    assert db_conn is not None
    assert db_conn.credentials_encrypted is not None
    assert db_conn.credentials_encrypted.startswith("encv1:")
    assert "app-password-secreta" not in db_conn.credentials_encrypted

    # Testa configuração Google OAuth + authorize + callback
    put_oauth = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/config",
        headers=owner_headers,
        json={"client_id": "12345.apps.googleusercontent.com", "client_secret": "GOCSPX-secret", "is_enabled": True},
    )
    assert put_oauth.status_code == 200, put_oauth.text
    assert put_oauth.json()["workspace_override_configured"] is True

    auth_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/authorize",
        headers=owner_headers,
        json={"connection_name": "Diretoria Google", "return_path": "/tools/importar-emails"},
    )
    assert auth_resp.status_code == 200, auth_resp.text
    auth_url = auth_resp.json()["authorization_url"]
    assert urlparse(auth_url).hostname == "accounts.google.com"

    # Callback com state adulterado falha com 400
    bad_cb = await client.get("/api/v1/toolbox/oauth/google/callback?code=abc&state=tampered")
    assert bad_cb.status_code == 400

    # Cria conta Webmail de destino para o job
    target_acc = WebmailAccount(
        workspace_id=uuid.UUID(ws_id),
        email_address="destino@softforge.com",
        slug="destino-softforge",
        display_name="Destino SoftForge",
        stalwart_account_id="acc-stalwart-1",
        account_type="personal",
        is_active=True,
    )
    db_session.add(target_acc)
    await db_session.commit()
    await db_session.refresh(target_acc)

    targets_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/target-accounts", headers=owner_headers
    )
    assert targets_resp.status_code == 200
    assert len(targets_resp.json()) == 1

    # Cria Job de importação
    job_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs",
        headers=owner_headers,
        json={
            "connection_id": conn_data["id"],
            "target_webmail_account_id": str(target_acc.id),
            "options": {"include_trash_spam": False, "max_message_mb": 10, "create_missing_folders": True},
        },
    )
    assert job_resp.status_code == 201, job_resp.text
    job_id = job_resp.json()["id"]

    # Executa process_import_batch simulando 3 mensagens (1 sucesso com pasta customizada, 1 arquivada, 1 falha, 1 grande)
    fake_stalwart = FakeImportStalwartClient()
    fake_stalwart.fail_keys.add("TRIGGER_FAIL")
    monkeypatch.setattr(toolbox_service, "get_stalwart_client", lambda: fake_stalwart)

    async def _fake_fetch_batch(**kwargs: Any) -> dict[str, Any]:
        already: set[str] = kwargs["already_imported_keys"]
        candidates = [
            FetchedEmail(
                external_key="gm:1001",
                raw_rfc822=b"Subject: Contrato\r\n\r\nCorpo 1",
                size_bytes=28,
                received_at="2026-12-01T10:00:00Z",
                keywords={"$seen": True},
                system_roles=["inbox"],
                custom_labels=["Clientes/ACME"],
                folder_label="Clientes/ACME",
                subject="Contrato",
            ),
            FetchedEmail(
                external_key="gm:1002",
                raw_rfc822=b"Subject: Arquivada\r\n\r\nCorpo 2",
                size_bytes=29,
                received_at="2026-12-02T10:00:00Z",
                keywords={},
                system_roles=["archive"],
                custom_labels=[],
                folder_label="Arquivo",
                subject="Arquivada",
            ),
            FetchedEmail(
                external_key="gm:1003",
                raw_rfc822=b"Subject: TRIGGER_FAIL\r\n\r\nCorpo 3",
                size_bytes=32,
                received_at="2026-12-03T10:00:00Z",
                keywords={},
                system_roles=["inbox"],
                custom_labels=[],
                folder_label="Inbox",
                subject="TRIGGER_FAIL",
            ),
            FetchedEmail(
                external_key="gm:1004",
                raw_rfc822=b"",
                size_bytes=25 * 1024 * 1024,
                received_at="2026-12-04T10:00:00Z",
                keywords={},
                system_roles=["inbox"],
                custom_labels=[],
                folder_label="Inbox",
                subject="Gigante",
            ),
        ]
        items = [c for c in candidates if c.external_key not in already]
        return {
            "items": items,
            "cursor": {"mode": "gmail_all", "last_uid": 4},
            "done": True,
            "total_discovered": 4,
            "current_folder": "Todos os e-mails",
        }

    monkeypatch.setattr(toolbox_service, "fetch_imap_batch", _fake_fetch_batch)

    batch_res = await toolbox_service.process_import_batch(db_session, uuid.UUID(job_id))
    assert batch_res["status"] == "completed_with_errors"
    assert batch_res["continue"] is False
    assert len(fake_stalwart.imported) == 2

    # Verifica se pasta Arquivo e hierarquia Clientes/ACME foram criadas no Stalwart
    names = {m["name"] for m in fake_stalwart.mailboxes}
    assert {"Arquivo", "Clientes", "ACME"}.issubset(names)

    # Consulta erros do job (deve expor created_at e updated_at ordenados pela última ocorrência)
    errs_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job_id}/errors", headers=owner_headers
    )
    assert errs_resp.status_code == 200
    errs = errs_resp.json()
    assert len(errs) == 2
    for err_item in errs:
        assert err_item["created_at"]
        assert err_item["updated_at"]
    assert errs[0]["updated_at"] >= errs[1]["updated_at"]

    # Delta Sync não deve duplicar os 2 já importados (gm:1001 e gm:1002)
    delta_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job_id}/delta", headers=owner_headers
    )
    assert delta_resp.status_code == 200
    assert delta_resp.json()["runs_count"] == 2
    assert delta_resp.json()["status"] == "pending"

    delta_batch = await toolbox_service.process_import_batch(db_session, uuid.UUID(job_id))
    assert delta_batch["status"] == "completed_with_errors"
    # Somente os 2 válidos da primeira rodada devem existir no Stalwart (nenhum duplicado)
    assert len(fake_stalwart.imported) == 2

    # Pausar / Retomar / Cancelar em um novo job
    job2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs",
        headers=owner_headers,
        json={"connection_id": conn_data["id"], "target_webmail_account_id": str(target_acc.id)},
    )
    job2_id = job2.json()["id"]
    paused = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job2_id}/pause", headers=owner_headers
    )
    assert paused.status_code == 200 and paused.json()["status"] == "paused"

    resumed = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job2_id}/resume", headers=owner_headers
    )
    assert resumed.status_code == 200 and resumed.json()["status"] == "pending"

    cancelled = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job2_id}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"

    # Exclui conexão
    del_conn = await client.delete(
        f"/api/v1/workspaces/{ws_id}/toolbox/connections/{conn_data['id']}", headers=owner_headers
    )
    assert del_conn.status_code == 204


@pytest.mark.asyncio
async def test_google_oauth_secret_reveal_rbac_audit_and_no_global_leak(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.config import settings
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    owner_headers, _ = await _register_and_login(
        client, f"gsec-owner-{uuid.uuid4().hex[:6]}@sf.dev", "Owner Google"
    )
    ws_resp = await client.post(
        "/api/v1/workspaces", json={"name": "WS Google Secret"}, headers=owner_headers
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "global-google-cid")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "global-google-secret")

    cfg_before = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/config",
        headers=owner_headers,
    )
    assert cfg_before.status_code == 200
    assert cfg_before.json()["has_workspace_secret"] is False

    reveal_missing = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/secret/reveal",
        headers=owner_headers,
    )
    assert reveal_missing.status_code == 404
    assert "global-google-secret" not in reveal_missing.text

    put_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/config",
        headers=owner_headers,
        json={
            "client_id": "ws-google-cid.apps.googleusercontent.com",
            "client_secret": "GOCSPX-ws-secret-777",
            "is_enabled": True,
        },
    )
    assert put_res.status_code == 200
    assert put_res.json()["has_workspace_secret"] is True

    audit_calls: list[dict[str, Any]] = []

    async def _fake_audit(**kwargs: Any) -> str:
        audit_calls.append(kwargs)
        return "audit-google-1"

    monkeypatch.setattr(toolbox_service, "log_audit_event", _fake_audit)

    reveal_ok = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/secret/reveal",
        headers=owner_headers,
    )
    assert reveal_ok.status_code == 200
    assert reveal_ok.json()["client_secret"] == "GOCSPX-ws-secret-777"
    assert reveal_ok.headers.get("cache-control") == "no-store"
    assert reveal_ok.headers.get("pragma") == "no-cache"
    assert len(audit_calls) == 1
    assert audit_calls[0]["action"] == "toolbox.google_oauth_secret.revealed"

    member_headers, _ = await _register_and_login(
        client, f"gsec-member-{uuid.uuid4().hex[:6]}@sf.dev", "Member Google"
    )
    me_resp = await client.get("/api/v1/auth/me", headers=member_headers)
    assert me_resp.status_code == 200
    member_id = me_resp.json()["id"]
    db_session.add(
        WorkspaceMember(
            workspace_id=uuid.UUID(ws_id),
            user_id=uuid.UUID(member_id),
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.commit()

    reveal_member = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/secret/reveal",
        headers=member_headers,
    )
    assert reveal_member.status_code == 403


def test_normalize_imap_password_for_gmail_app_password() -> None:
    assert normalize_imap_password("imap.gmail.com", "fjdr bwyk gbiy ooop") == "fjdrbwykgbiyooop"
    assert (
        normalize_imap_password("IMAP.GOOGLEMAIL.COM", " abcd efgh ijkl mnop ")
        == "abcdefghijklmnop"
    )
    assert normalize_imap_password("imap.gmail.com", "SenhaComum#2026") == "SenhaComum#2026"
    assert (
        normalize_imap_password("imap.zoho.com", "fjdr bwyk gbiy ooop")
        == "fjdr bwyk gbiy ooop"
    )


@pytest.mark.asyncio
async def test_imap_auth_failure_returns_422_and_normalizes_gmail_app_password(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_headers, ws_id = await _register_and_login(
        client,
        f"imap422-{uuid.uuid4().hex[:6]}@sf.dev",
        "Owner IMAP 422",
        create_workspace=True,
    )

    class _FakeImapSslFail:
        def __init__(self, host: str, port: int, ssl_context: Any = None, timeout: int = 25) -> None:
            self.host = host
            self.port = port

        def login(self, user: str, password: str) -> tuple[str, list[bytes]]:
            raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials (Failure)")

        def logout(self) -> tuple[str, list[bytes]]:
            return "BYE", []

    monkeypatch.setattr(imaplib, "IMAP4_SSL", _FakeImapSslFail)

    fail_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/connections/imap",
        headers=owner_headers,
        json={
            "name": "Gmail Workspace",
            "provider": "gmail_imap",
            "source_email": "milena@redepronta.com",
            "password": "SenhaComum#2026",
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "imap_security": "ssl",
            "test_on_create": True,
        },
    )
    assert fail_resp.status_code == 422, fail_resp.text
    fail_body = fail_resp.json()
    assert fail_body["error"] == "TOOLBOX_IMAP_AUTH_FAILED"
    assert "Senha de App" in fail_body["message"]

    captured_passwords: list[str] = []

    async def _fake_test_imap(**kwargs: Any) -> tuple[list[ToolboxFolderInfo], int, bool]:
        captured_passwords.append(str(kwargs["password"]))
        return (
            [ToolboxFolderInfo(id="INBOX", name="INBOX", role="inbox", messages_total=1)],
            1,
            True,
        )

    monkeypatch.setattr(toolbox_service, "test_and_list_imap_folders", _fake_test_imap)

    ok_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/connections/imap",
        headers=owner_headers,
        json={
            "name": "Gmail App Password",
            "provider": "gmail_imap",
            "source_email": "milena@redepronta.com",
            "password": "abcd efgh ijkl mnop",
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "imap_security": "ssl",
            "test_on_create": True,
        },
    )
    assert ok_resp.status_code == 201, ok_resp.text
    assert captured_passwords == ["abcdefghijklmnop"]

    db_conn = (
        await db_session.scalars(
            select(ToolboxMailConnection).where(
                ToolboxMailConnection.id == uuid.UUID(ok_resp.json()["id"])
            )
        )
    ).first()
    assert db_conn is not None
    decrypted = toolbox_crypto.decrypt_json(db_conn.credentials_encrypted or "")
    assert decrypted["password"] == "abcdefghijklmnop"


@pytest.mark.asyncio
async def test_google_and_gmail_upstream_auth_failures_never_return_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _handler_401(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler_401)) as fake_client:
        with pytest.raises(AppException) as gmail_exc:
            await _gmail_get_with_retry(
                fake_client,
                "https://gmail.googleapis.com/gmail/v1/users/me/labels",
                "expired-token",
            )
    assert gmail_exc.value.status_code == 422
    assert gmail_exc.value.code == "TOOLBOX_GMAIL_UNAUTHORIZED"

    with pytest.raises(AppException) as missing_exc:
        await oauth_google.refresh_google_access_token(
            refresh_token="   ",
            client_id="cid",
            client_secret="sec",
        )
    assert missing_exc.value.status_code == 422
    assert missing_exc.value.code == "TOOLBOX_GOOGLE_REFRESH_MISSING"

    class _FakeHttpClient:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self._status = status_code
            self._payload = payload

        async def __aenter__(self) -> _FakeHttpClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, *args: Any, **kwargs: Any) -> httpx.Response:
            return httpx.Response(self._status, json=self._payload)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *_args, **_kwargs: _FakeHttpClient(400, {"error": "invalid_grant"}),
    )
    with pytest.raises(AppException) as revoked_exc:
        await oauth_google.refresh_google_access_token(
            refresh_token="refresh-123",
            client_id="cid",
            client_secret="sec",
        )
    assert revoked_exc.value.status_code == 422
    assert revoked_exc.value.code == "TOOLBOX_GOOGLE_REFRESH_FAILED"

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *_args, **_kwargs: _FakeHttpClient(200, {"expires_in": 3600}),
    )
    with pytest.raises(AppException) as invalid_exc:
        await oauth_google.refresh_google_access_token(
            refresh_token="refresh-123",
            client_id="cid",
            client_secret="sec",
        )
    assert invalid_exc.value.status_code == 502
    assert invalid_exc.value.code == "TOOLBOX_GOOGLE_REFRESH_FAILED"


@pytest.mark.asyncio
async def test_stalwart_upload_blob_rate_limit_and_find_by_message_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    sc = StalwartClient(base_url="http://127.0.0.1:18080", admin_user="admin", admin_password="pw")
    sleep_calls: list[float] = []

    async def _noop_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr(asyncio, "sleep", _noop_sleep)

    attempts = 0

    class _Fake429Client:
        async def __aenter__(self) -> _Fake429Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, *args: Any, **kwargs: Any) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(429, headers={"Retry-After": "45"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda *_a, **_kw: _Fake429Client())

    with pytest.raises(AppException) as rfc_exc:
        await sc.upload_blob("dest@uai21.com", "acc-1", b"Subject: X\r\n\r\nHi", "message/rfc822")
    assert rfc_exc.value.status_code == 429
    assert rfc_exc.value.code == "STALWART_RATE_LIMITED"
    assert rfc_exc.value.details == {"retry_after": 45}
    assert "mensagem RFC822" in rfc_exc.value.message
    assert attempts == 3
    assert len(sleep_calls) == 2

    with pytest.raises(AppException) as att_exc:
        await sc.upload_blob("dest@uai21.com", "acc-1", b"%PDF", "application/pdf")
    assert att_exc.value.status_code == 429
    assert "anexo" in att_exc.value.message

    captured_calls: list[list[Any]] = []

    async def _fake_jmap_find(
        using: list[str], method_calls: list[list[Any]], mailbox_email: str | None = None
    ) -> dict[str, Any]:
        captured_calls.extend(method_calls)
        return {
            "methodResponses": [
                ["Email/query", {"ids": ["em-existing-1"]}, "0"],
                [
                    "Email/get",
                    {
                        "list": [
                            {
                                "id": "em-existing-1",
                                "messageId": ["msg-abc@empresa.com"],
                                "mailboxIds": {"mb-inbox": True},
                            }
                        ]
                    },
                    "1",
                ],
            ]
        }

    monkeypatch.setattr(sc, "jmap_call", _fake_jmap_find)
    found = await sc.find_email_by_message_id(
        "dest@uai21.com",
        "acc-1",
        "<msg-abc@empresa.com>",
        received_at="2026-03-06T13:18:25Z",
    )
    assert found == {"id": "em-existing-1", "mailboxIds": {"mb-inbox": True}}
    query_filter = captured_calls[0][1]["filter"]
    assert query_filter["after"] == "2026-03-06T13:18:20Z"
    assert query_filter["before"] == "2026-03-06T13:18:30Z"

    not_found = await sc.find_email_by_message_id(
        "dest@uai21.com",
        "acc-1",
        "<outro-id@empresa.com>",
        received_at="2026-03-06T13:18:25Z",
    )
    assert not_found is None


@pytest.mark.asyncio
async def test_toolbox_import_rate_limit_preserves_cursor_and_delta_upserts_without_duplicates(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import timedelta

    from src.core.queue import get_fake_queue
    from src.core.queue.tasks import run_toolbox_email_import_batch_task
    from src.slices.toolbox.models import ToolboxMailImportItem, ToolboxMailImportJob

    owner_headers, ws_id = await _register_and_login(
        client,
        f"owner.retry.{uuid.uuid4().hex[:6]}@softforge.com",
        "Owner Retry",
        create_workspace=True,
    )

    async def _fake_test_imap(**kwargs: Any) -> tuple[list[ToolboxFolderInfo], int, bool]:
        return ([ToolboxFolderInfo(id="INBOX", name="INBOX", role="inbox", messages_total=4)], 4, True)

    monkeypatch.setattr(toolbox_service, "test_and_list_imap_folders", _fake_test_imap)
    conn_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/connections/imap",
        headers=owner_headers,
        json={
            "name": "Origem Retry",
            "provider": "gmail_imap",
            "source_email": "origem.retry@empresa.com",
            "password": "app-password-retry",
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "imap_security": "ssl",
            "test_on_create": True,
        },
    )
    assert conn_resp.status_code == 201, conn_resp.text

    target_acc = WebmailAccount(
        workspace_id=uuid.UUID(ws_id),
        email_address="destino.retry@softforge.com",
        slug="destino-retry",
        display_name="Destino Retry",
        stalwart_account_id="acc-stalwart-retry",
        account_type="personal",
        is_active=True,
    )
    db_session.add(target_acc)
    await db_session.commit()
    await db_session.refresh(target_acc)

    job_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs",
        headers=owner_headers,
        json={
            "connection_id": conn_resp.json()["id"],
            "target_webmail_account_id": str(target_acc.id),
            "options": {"include_trash_spam": False, "max_message_mb": 10, "create_missing_folders": True},
        },
    )
    assert job_resp.status_code == 201, job_resp.text
    job_id = uuid.UUID(job_resp.json()["id"])

    fake_stalwart = FakeImportStalwartClient()
    fake_stalwart.rate_limit_keys.add("TRIGGER_429")
    monkeypatch.setattr(toolbox_service, "get_stalwart_client", lambda: fake_stalwart)

    candidates = [
        FetchedEmail(
            external_key="gm:2001",
            raw_rfc822=b"Subject: Msg 1\r\n\r\nBody 1",
            size_bytes=24,
            received_at="2026-12-01T10:00:00Z",
            keywords={"$seen": True},
            system_roles=["inbox"],
            custom_labels=[],
            folder_label="Inbox",
            message_id_header="<m1@empresa.com>",
            subject="Msg 1",
        ),
        FetchedEmail(
            external_key="gm:2002",
            raw_rfc822=b"Subject: TRIGGER_429\r\n\r\nBody 2",
            size_bytes=30,
            received_at="2026-12-02T10:00:00Z",
            keywords={},
            system_roles=["inbox"],
            custom_labels=[],
            folder_label="Inbox",
            message_id_header="<m2@empresa.com>",
            subject="Msg 2",
        ),
        FetchedEmail(
            external_key="gm:2003",
            raw_rfc822=b"Subject: FAIL_LATER_OK\r\n\r\nBody 3",
            size_bytes=32,
            received_at="2026-12-03T10:00:00Z",
            keywords={},
            system_roles=["inbox"],
            custom_labels=[],
            folder_label="Inbox",
            message_id_header="<m3@empresa.com>",
            subject="Msg 3",
        ),
        FetchedEmail(
            external_key="gm:2004",
            raw_rfc822=b"Subject: FAIL_ALREADY_REMOTE\r\n\r\nBody 4",
            size_bytes=38,
            received_at="2026-12-04T10:00:00Z",
            keywords={},
            system_roles=["inbox"],
            custom_labels=["Clientes/ACME"],
            folder_label="Clientes/ACME",
            message_id_header="<already-in-stalwart@empresa.com>",
            subject="Msg 4",
        ),
    ]

    async def _fake_fetch_batch(**kwargs: Any) -> dict[str, Any]:
        already: set[str] = kwargs["already_imported_keys"]
        items = [c for c in candidates if c.external_key not in already]
        return {
            "items": items,
            "cursor": {"mode": "gmail_all", "last_uid": 4},
            "done": True,
            "total_discovered": 4,
            "current_folder": "Todos os e-mails",
        }

    monkeypatch.setattr(toolbox_service, "fetch_imap_batch", _fake_fetch_batch)

    # Rodada 1: HTTP 429 no item 2 -> preserva cursor anterior, não grava item como failed e agenda _defer_by=60s
    fake_queue = get_fake_queue()
    fake_queue.clear()

    class _SessionCtx:
        async def __aenter__(self) -> AsyncSession:
            return db_session

        async def __aexit__(self, *args: Any) -> None:
            return None

    res1 = await run_toolbox_email_import_batch_task({"session_maker": lambda: _SessionCtx()}, str(job_id))
    assert res1 == {"status": "running", "continue": True, "defer_seconds": 60}
    assert len(fake_queue.jobs) == 1
    assert fake_queue.jobs[0]["kwargs"].get("_defer_by") == timedelta(seconds=60)

    job_row = await db_session.get(ToolboxMailImportJob, job_id)
    assert job_row is not None
    assert job_row.cursor_json == {}
    assert job_row.imported_count == 1
    assert job_row.failed_count == 0

    # Rodada 2: libera 429, mas falha 2003 e 2004 com 422 permanente
    fake_stalwart.rate_limit_keys.clear()
    fake_stalwart.fail_keys.update({"FAIL_LATER_OK", "FAIL_ALREADY_REMOTE"})
    res2 = await toolbox_service.process_import_batch(db_session, job_id)
    assert res2 == {"status": "completed_with_errors", "continue": False}
    await db_session.refresh(job_row)
    assert job_row.imported_count == 2
    assert job_row.failed_count == 2
    assert job_row.processed_count == 4

    # Rodada 3 (Delta): 2003 agora importa e 2004 já existe no Stalwart (dedup por Message-ID sem re-upload)
    fake_stalwart.fail_keys.clear()
    fake_stalwart.existing_by_mid["already-in-stalwart@empresa.com"] = {
        "id": "em-remote-99",
        "mailboxIds": {"mb-inbox": True},
    }
    imported_before_delta = len(fake_stalwart.imported)

    delta_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/jobs/{job_id}/delta", headers=owner_headers
    )
    assert delta_resp.status_code == 200
    db_session.expire_all()

    res3 = await toolbox_service.process_import_batch(db_session, job_id)
    assert res3 == {"status": "completed", "continue": False}

    # Somente gm:2003 foi enviado via import_email; gm:2004 foi reconciliado sem duplicar no Stalwart
    assert len(fake_stalwart.imported) == imported_before_delta + 1
    assert len(fake_stalwart.updated_emails) == 1
    assert "em-remote-99" in fake_stalwart.updated_emails[0]["updates"]

    await db_session.refresh(job_row)
    assert job_row.status == "completed"
    assert job_row.imported_count == 4
    assert job_row.failed_count == 0
    assert job_row.skipped_count == 0
    assert job_row.processed_count == 4
    assert job_row.total_discovered == 4

    item_2004 = (
        await db_session.scalars(
            select(ToolboxMailImportItem).where(
                ToolboxMailImportItem.workspace_id == uuid.UUID(ws_id),
                ToolboxMailImportItem.external_key == "gm:2004",
            )
        )
    ).first()
    assert item_2004 is not None
    assert item_2004.status == "imported"
    assert item_2004.stalwart_email_id == "em-remote-99"
    assert item_2004.error_message is None
