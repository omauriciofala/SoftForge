"""Conector Gmail API (OAuth 2.0) para extração segura e idempotente de mensagens."""

from __future__ import annotations

import asyncio
import base64
import email as email_stdlib
from datetime import UTC, datetime
from email.header import decode_header, make_header
from typing import Any

import httpx

from src.core.errors import AppException
from src.slices.toolbox.connectors import FetchedEmail
from src.slices.toolbox.schemas import ToolboxFolderInfo, ToolboxMailImportOptions

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

_IGNORED_GMAIL_API_LABELS = frozenset(
    {
        "IMPORTANT",
        "CHAT",
        "CATEGORY_PERSONAL",
        "CATEGORY_SOCIAL",
        "CATEGORY_PROMOTIONS",
        "CATEGORY_UPDATES",
        "CATEGORY_FORUMS",
    }
)


async def _gmail_get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    access_token: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {access_token}"}
    for attempt in range(4):
        resp = await client.get(url, headers=headers, params=params)
        if resp.status_code == 401:
            raise AppException(
                message="Token Google expirado ou inválido.",
                status_code=401,
                code="TOOLBOX_GMAIL_UNAUTHORIZED",
            )
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
            await asyncio.sleep(1.5 * (2**attempt))
            continue
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro na Gmail API (HTTP {resp.status_code}): {resp.text[:240]}",
                status_code=502,
                code="TOOLBOX_GMAIL_API_ERROR",
            )
        return dict(resp.json())
    raise AppException(
        message="Gmail API indisponível após múltiplas tentativas.",
        status_code=502,
        code="TOOLBOX_GMAIL_API_ERROR",
    )


async def list_gmail_labels(access_token: str) -> tuple[list[ToolboxFolderInfo], dict[str, str], int]:
    """Lista labels do Gmail via OAuth e estima o total de mensagens."""
    async with httpx.AsyncClient(timeout=25.0) as client:
        data = await _gmail_get_with_retry(client, f"{GMAIL_API_BASE}/labels", access_token)
        raw_labels = list(data.get("labels") or [])

        # Busca detalhes dos principais labels de sistema e primeiros marcadores do usuário para contagem
        priority_ids = [
            str(lbl["id"])
            for lbl in raw_labels
            if str(lbl.get("id") or "") in ("INBOX", "SENT", "DRAFT", "TRASH", "SPAM")
            or str(lbl.get("type") or "") == "user"
        ][:25]

        async def _load_detail(label_id: str) -> dict[str, Any] | None:
            try:
                return await _gmail_get_with_retry(
                    client, f"{GMAIL_API_BASE}/labels/{label_id}", access_token
                )
            except Exception:
                return None

        details_list = await asyncio.gather(*(_load_detail(lid) for lid in priority_ids))
        details_by_id = {str(d["id"]): d for d in details_list if isinstance(d, dict) and d.get("id")}

        # Consulta rápida do profile para totalMessages da caixa
        estimated = 0
        try:
            profile = await _gmail_get_with_retry(client, f"{GMAIL_API_BASE}/profile", access_token)
            estimated = int(profile.get("messagesTotal") or 0)
        except Exception:
            estimated = 0

    label_name_map: dict[str, str] = {}
    folders: list[ToolboxFolderInfo] = []
    role_map = {
        "INBOX": ("Entrada (INBOX)", "inbox"),
        "SENT": ("Enviados", "sent"),
        "DRAFT": ("Rascunhos", "drafts"),
        "TRASH": ("Lixeira", "trash"),
        "SPAM": ("Spam", "junk"),
    }

    for lbl in raw_labels:
        lid = str(lbl.get("id") or "")
        lname = str(lbl.get("name") or lid)
        ltype = str(lbl.get("type") or "user")
        if lid:
            label_name_map[lid] = lname
        if lid in _IGNORED_GMAIL_API_LABELS or lid in ("STARRED", "UNREAD"):
            continue
        if ltype == "system" and lid not in role_map:
            continue
        display_name, role = role_map.get(lid, (lname, None))
        detail = details_by_id.get(lid) or {}
        total = detail.get("messagesTotal")
        folders.append(
            ToolboxFolderInfo(
                id=lid,
                name=display_name,
                role=role,
                messages_total=int(total) if total is not None else None,
            )
        )
    return folders, label_name_map, estimated


def build_gmail_search_query(options: ToolboxMailImportOptions) -> str:
    """Constrói query de busca compatível com Gmail API `messages.list(q=...)`."""
    parts: list[str] = []
    if not options.include_trash_spam:
        parts.append("-in:spam -in:trash")
    if options.since_date:
        parts.append(f"after:{options.since_date.replace('-', '/')}")
    if options.selected_labels:
        escaped = [f'label:"{lbl}"' for lbl in options.selected_labels if lbl.strip()]
        if escaped:
            parts.append("(" + " OR ".join(escaped) + ")")
    return " ".join(parts).strip()


def _map_gmail_api_labels(
    label_ids: list[str],
    label_name_map: dict[str, str],
) -> tuple[list[str], list[str], dict[str, bool]]:
    system_roles: list[str] = []
    custom_labels: list[str] = []
    keywords: dict[str, bool] = {}

    label_set = set(label_ids)
    if "UNREAD" not in label_set:
        keywords["$seen"] = True
    if "STARRED" in label_set:
        keywords["$flagged"] = True
    if "DRAFT" in label_set:
        keywords["$draft"] = True

    for lid in label_ids:
        if lid == "INBOX":
            system_roles.append("inbox")
        elif lid == "SENT":
            system_roles.append("sent")
        elif lid == "DRAFT":
            system_roles.append("drafts")
        elif lid == "TRASH":
            system_roles.append("trash")
        elif lid == "SPAM":
            system_roles.append("junk")
        elif lid in ("UNREAD", "STARRED") or lid in _IGNORED_GMAIL_API_LABELS:
            continue
        else:
            name = label_name_map.get(lid) or lid
            if name and not name.startswith("CATEGORY_") and name not in custom_labels:
                custom_labels.append(name)

    if not system_roles and not custom_labels:
        system_roles.append("archive")
    elif (
        "inbox" not in system_roles
        and "sent" not in system_roles
        and "drafts" not in system_roles
        and "trash" not in system_roles
        and "junk" not in system_roles
    ):
        system_roles.append("archive")

    return system_roles, custom_labels, keywords


def _extract_headers_preview(raw_rfc822: bytes) -> tuple[str | None, str | None]:
    try:
        end_idx = raw_rfc822.find(b"\r\n\r\n")
        if end_idx == -1:
            end_idx = raw_rfc822.find(b"\n\n")
        head = raw_rfc822[:end_idx] if end_idx != -1 else raw_rfc822[:16384]
        msg = email_stdlib.message_from_bytes(head)
        subj_raw = msg.get("Subject")
        subj = str(make_header(decode_header(subj_raw))).strip()[:480] if subj_raw else None
        mid_raw = msg.get("Message-ID")
        mid = mid_raw.strip()[:500] if mid_raw else None
        return subj, mid
    except Exception:
        return None, None


async def fetch_gmail_api_batch(
    *,
    access_token: str,
    label_name_map: dict[str, str],
    options: ToolboxMailImportOptions,
    cursor: dict[str, Any],
    already_imported_keys: set[str],
    batch_limit: int = 40,
) -> dict[str, Any]:
    """Busca o próximo lote de mensagens via Gmail API (format=raw) sem pular itens entre páginas."""
    query = build_gmail_search_query(options)
    next_page_token: str | None = cursor.get("page_token") or None
    pending_ids: list[str] = [str(x) for x in (cursor.get("pending_ids") or []) if str(x).strip()]
    list_exhausted = bool(cursor.get("list_exhausted", False))
    total_estimate = int(cursor.get("total_estimate") or 0)
    max_bytes = options.max_message_mb * 1024 * 1024

    fetched: list[FetchedEmail] = []

    async with httpx.AsyncClient(timeout=45.0) as client:
        while len(fetched) < batch_limit:
            if not pending_ids:
                if list_exhausted:
                    break
                params: dict[str, Any] = {
                    "maxResults": 100,
                    "includeSpamTrash": "true" if options.include_trash_spam else "false",
                }
                if query:
                    params["q"] = query
                if next_page_token:
                    params["pageToken"] = next_page_token

                listing = await _gmail_get_with_retry(
                    client, f"{GMAIL_API_BASE}/messages", access_token, params=params
                )
                if total_estimate == 0:
                    total_estimate = int(listing.get("resultSizeEstimate") or 0)

                pending_ids = [
                    str(ref.get("id") or "").strip()
                    for ref in (listing.get("messages") or [])
                    if str(ref.get("id") or "").strip()
                ]
                next_page_token = listing.get("nextPageToken")
                if not next_page_token:
                    list_exhausted = True
                if not pending_ids and list_exhausted:
                    break
                continue

            msg_id = pending_ids.pop(0)
            ext_key = f"gmail:{msg_id}"
            if ext_key in already_imported_keys:
                continue

            msg_data = await _gmail_get_with_retry(
                client,
                f"{GMAIL_API_BASE}/messages/{msg_id}",
                access_token,
                params={"format": "raw"},
            )
            size_est = int(msg_data.get("sizeEstimate") or 0)
            raw_b64 = str(msg_data.get("raw") or "")
            raw_bytes = b""
            if raw_b64 and size_est <= max_bytes:
                padded = raw_b64 + "=" * (-len(raw_b64) % 4)
                raw_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))

            actual_size = len(raw_bytes) if raw_bytes else size_est
            label_ids = [str(x) for x in (msg_data.get("labelIds") or [])]
            sys_roles, custom_labels, keywords = _map_gmail_api_labels(label_ids, label_name_map)
            internal_ms = msg_data.get("internalDate")
            received_at: str | None = None
            if internal_ms:
                try:
                    dt_obj = datetime.fromtimestamp(int(internal_ms) / 1000.0, tz=UTC)
                    received_at = dt_obj.strftime("%Y-%m-%dT%H:%M:%SZ")
                except Exception:
                    received_at = None

            subj, mid_hdr = _extract_headers_preview(raw_bytes) if raw_bytes else (None, None)
            folder_label = custom_labels[0] if custom_labels else (sys_roles[0] if sys_roles else "Arquivo")

            fetched.append(
                FetchedEmail(
                    external_key=ext_key,
                    raw_rfc822=raw_bytes if actual_size <= max_bytes else b"",
                    size_bytes=actual_size,
                    received_at=received_at,
                    keywords=keywords,
                    system_roles=sys_roles,
                    custom_labels=custom_labels,
                    folder_label=folder_label,
                    message_id_header=mid_hdr,
                    subject=subj,
                )
            )

    done = list_exhausted and not pending_ids
    return {
        "items": fetched,
        "cursor": {
            "mode": "gmail_api",
            "page_token": next_page_token,
            "pending_ids": pending_ids,
            "list_exhausted": list_exhausted,
            "total_estimate": total_estimate,
        },
        "done": done,
        "total_discovered": total_estimate,
        "current_folder": "Gmail API",
    }
