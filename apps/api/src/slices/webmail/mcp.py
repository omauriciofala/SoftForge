"""Ferramentas MCP nativas da fatia `webmail` (E-mail Corporativo Stalwart JMAP)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import ForbiddenException, NotFoundException
from src.slices.auth.models import User
from src.slices.webmail import service
from src.slices.webmail.schemas import EmailAddressEntry, WebmailDraftRequest, WebmailSendRequest
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

SLICE_MCP_META = {
    "slice_id": "webmail",
    "slice_label": "E-mail Corporativo (Stalwart JMAP)",
    "category": "addon",
    "description": "Leitura de caixas, busca de e-mails, visualização de threads, criação de rascunhos e envio via Stalwart JMAP.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_email_accounts",
        "description": "Lista as caixas de e-mail do Workspace acessíveis ao usuário autenticado.",
        "required_scope": "read",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_email_mailboxes",
        "description": "Lista as pastas (Inbox, Enviados, Rascunhos, customizadas) e contagens de não lidos.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "UUID da caixa ou 'all' para todas"},
            },
        },
    },
    {
        "name": "search_emails",
        "description": "Busca threads/mensagens de e-mail por escopo (personal, shared ou all), pasta, texto livre, não lidos ou anexos.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "default": "all"},
                "scope": {
                    "type": "string",
                    "enum": ["personal", "shared", "all"],
                    "default": "all",
                },
                "folder": {"type": "string", "default": "inbox"},
                "query": {"type": "string"},
                "unread_only": {"type": "boolean", "default": False},
                "has_attachment": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "get_email_thread",
        "description": "Lê todas as mensagens de uma conversa (thread) de e-mail com corpo e anexos.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "UUID da conta"},
                "thread_id": {"type": "string", "description": "ID da thread JMAP"},
            },
            "required": ["account_id", "thread_id"],
        },
    },
    {
        "name": "create_email_draft",
        "description": "Cria ou atualiza um rascunho na pasta Drafts de uma caixa autorizada.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "to": {"type": "array", "items": {"type": "string"}},
                "cc": {"type": "array", "items": {"type": "string"}},
                "subject": {"type": "string"},
                "text_body": {"type": "string"},
                "html_body": {"type": "string"},
            },
            "required": ["account_id", "subject"],
        },
    },
    {
        "name": "send_email_message",
        "description": "Envia um e-mail via SMTP Pessoal ou via caixa compartilhada autorizada no Stalwart JMAP.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "send_mode": {
                    "type": "string",
                    "enum": ["personal_smtp", "shared_account"],
                    "default": "personal_smtp",
                },
                "account_id": {"type": "string"},
                "to": {"type": "array", "items": {"type": "string"}},
                "cc": {"type": "array", "items": {"type": "string"}},
                "subject": {"type": "string"},
                "text_body": {"type": "string"},
                "html_body": {"type": "string"},
            },
            "required": ["to", "subject"],
        },
    },
]


def _to_entries(raw: Any) -> list[EmailAddressEntry]:
    if not isinstance(raw, list):
        return []
    out: list[EmailAddressEntry] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            out.append(EmailAddressEntry(email=item.strip()))
        elif isinstance(item, dict) and item.get("email"):
            out.append(EmailAddressEntry(email=str(item["email"]).strip(), name=item.get("name")))
    return out


async def _resolve_membership(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
) -> WorkspaceMember:
    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if member:
        return member
    if user.is_superuser:
        return WorkspaceMember(
            workspace_id=workspace_id,
            user_id=user.id,
            role=WorkspaceRole.OWNER,
        )
    raise ForbiddenException(message="Usuário sem acesso ao Workspace.")


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
) -> dict[str, Any]:
    membership = await _resolve_membership(session, workspace_id, user)

    if tool_name == "list_email_accounts":
        accs = await service.list_accessible_accounts_summary(session, workspace_id, user, membership)
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps([a.model_dump(mode="json") for a in accs], indent=2, ensure_ascii=False),
                }
            ]
        }

    if tool_name == "list_email_mailboxes":
        mboxes = await service.list_mailboxes_for_view(
            session, workspace_id, user, membership, account_id=arguments.get("account_id")
        )
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps([m.model_dump(mode="json") for m in mboxes], indent=2, ensure_ascii=False),
                }
            ]
        }

    if tool_name == "search_emails":
        scope_val = str(arguments.get("scope") or "all")
        if scope_val not in ("personal", "shared", "all"):
            scope_val = "all"
        res = await service.list_threads(
            session,
            workspace_id,
            user,
            membership,
            account_id=str(arguments.get("account_id") or "all"),
            scope=scope_val,  # type: ignore[arg-type]
            folder=str(arguments.get("folder") or "inbox"),
            q=arguments.get("query"),
            unread_only=bool(arguments.get("unread_only", False)),
            has_attachment=bool(arguments.get("has_attachment", False)),
            limit=max(1, min(int(arguments.get("limit") or 20), 100)),
        )
        return {
            "content": [{"type": "text", "text": json.dumps(res.model_dump(mode="json"), indent=2, ensure_ascii=False)}]
        }

    if tool_name == "get_email_thread":
        acc_id = uuid.UUID(str(arguments["account_id"]))
        detail = await service.get_thread_detail(
            session, workspace_id, acc_id, str(arguments["thread_id"]), user, membership
        )
        return {
            "content": [{"type": "text", "text": json.dumps(detail.model_dump(mode="json"), indent=2, ensure_ascii=False)}]
        }

    if tool_name == "create_email_draft":
        acc_id = uuid.UUID(str(arguments["account_id"]))
        draft = await service.save_draft_message(
            session,
            workspace_id,
            user,
            membership,
            WebmailDraftRequest(
                account_id=acc_id,
                to=_to_entries(arguments.get("to")),
                cc=_to_entries(arguments.get("cc")),
                subject=str(arguments.get("subject") or ""),
                text_body=str(arguments.get("text_body") or ""),
                html_body=str(arguments.get("html_body") or ""),
            ),
        )
        return {
            "content": [{"type": "text", "text": json.dumps(draft.model_dump(mode="json"), indent=2, ensure_ascii=False)}]
        }

    if tool_name == "send_email_message":
        raw_acc = str(arguments.get("account_id") or "").strip()
        optional_acc_id: uuid.UUID | None = uuid.UUID(raw_acc) if raw_acc else None
        raw_mode = str(arguments.get("send_mode") or "personal_smtp").strip()
        send_mode = "shared_account" if raw_mode == "shared_account" else "personal_smtp"
        sent = await service.send_email_message(
            session,
            workspace_id,
            user,
            membership,
            WebmailSendRequest(
                send_mode=send_mode,  # type: ignore[arg-type]
                account_id=optional_acc_id,
                to=_to_entries(arguments.get("to")),
                cc=_to_entries(arguments.get("cc")),
                subject=str(arguments.get("subject") or ""),
                text_body=str(arguments.get("text_body") or ""),
                html_body=str(arguments.get("html_body") or ""),
            ),
        )
        return {
            "content": [{"type": "text", "text": json.dumps(sent.model_dump(mode="json"), indent=2, ensure_ascii=False)}]
        }

    raise NotFoundException(message=f"Tool MCP '{tool_name}' desconhecida na fatia webmail.")
