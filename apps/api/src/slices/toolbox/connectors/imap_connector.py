"""Conector IMAP (com suporte nativo a extensões Gmail X-GM-EXT-1 e fallback genérico)."""

from __future__ import annotations

import asyncio
import base64
import email as email_stdlib
import hashlib
import imaplib
import re
import ssl
from datetime import UTC, datetime
from email.header import decode_header, make_header
from typing import Any

from src.core.errors import AppException
from src.slices.toolbox.connectors import FetchedEmail
from src.slices.toolbox.schemas import ToolboxFolderInfo, ToolboxMailImportOptions

_LIST_LINE_RE = re.compile(
    r'^\((?P<attrs>[^)]*)\)\s+(?:"(?P<delim>[^"]*)"|NIL)\s+(?P<name>.+)$'
)
_UID_RE = re.compile(rb"UID\s+(\d+)", re.IGNORECASE)
_SIZE_RE = re.compile(rb"RFC822\.SIZE\s+(\d+)", re.IGNORECASE)
_MSGID_RE = re.compile(rb"X-GM-MSGID\s+(\d+)", re.IGNORECASE)
_INTERNALDATE_RE = re.compile(rb'INTERNALDATE\s+"([^"]+)"', re.IGNORECASE)
_FLAGS_RE = re.compile(rb"FLAGS\s+\(([^)]*)\)", re.IGNORECASE)
_LABELS_RE = re.compile(rb"X-GM-LABELS\s+\((.*)\)", re.IGNORECASE | re.DOTALL)
_STATUS_MESSAGES_RE = re.compile(rb"MESSAGES\s+(\d+)", re.IGNORECASE)

_IGNORED_GMAIL_SYSTEM_LABELS = frozenset(
    {
        "\\important",
        "\\muted",
        "\\all",
        "\\allmail",
        "\\starred",
        "\\unread",
        "\\chat",
    }
)

_GMAIL_IMAP_HOSTS = frozenset({"imap.gmail.com", "imap.googlemail.com"})
_GMAIL_APP_PASSWORD_RE = re.compile(r"^[A-Za-z]{16}$")


def _is_gmail_imap_host(host: str) -> bool:
    return (host or "").strip().lower() in _GMAIL_IMAP_HOSTS


def normalize_imap_password(host: str, password: str) -> str:
    """Remove espaços de Senhas de App de 16 letras coladas para Gmail / Google Workspace."""
    if not password or not _is_gmail_imap_host(host):
        return password
    compact = re.sub(r"\s+", "", password)
    if _GMAIL_APP_PASSWORD_RE.match(compact):
        return compact
    return password


def _build_imap_auth_error_message(host: str, detail: str | None = None) -> str:
    if _is_gmail_imap_host(host):
        raw = (detail or "").lower()
        if (
            not raw
            or "authenticationfailed" in raw
            or "invalid credentials" in raw
            or "application-specific password" in raw
            or "web login required" in raw
        ):
            return (
                "O Google Workspace/Gmail recusou a autenticação IMAP. "
                "Senhas comuns da conta Google não funcionam mais no IMAP: "
                "ative a verificação em 2 etapas e o acesso IMAP no Gmail, "
                "gere uma Senha de App de 16 caracteres em myaccount.google.com/apppasswords "
                "ou conecte via Google OAuth 2.0."
            )
    if detail:
        return f"Falha de autenticação IMAP em {host}: {detail}"
    return f"Credenciais IMAP recusadas pelo servidor {host}."


def decode_imap_utf7(raw: str) -> str:
    """Decodifica nomes de pastas/marcadores codificados em IMAP Modified UTF-7 (RFC 3501)."""
    if not raw or "&" not in raw:
        return raw
    out: list[str] = []
    idx = 0
    length = len(raw)
    while idx < length:
        ch = raw[idx]
        if ch != "&":
            out.append(ch)
            idx += 1
            continue
        end_idx = raw.find("-", idx + 1)
        if end_idx == -1:
            out.append(raw[idx:])
            break
        if end_idx == idx + 1:
            out.append("&")
            idx = end_idx + 1
            continue
        b64_part = raw[idx + 1 : end_idx].replace(",", "/")
        padded = b64_part + "=" * (-len(b64_part) % 4)
        try:
            decoded = base64.b64decode(padded).decode("utf-16-be")
            out.append(decoded)
        except Exception:
            out.append(raw[idx : end_idx + 1])
        idx = end_idx + 1
    return "".join(out)


def parse_gmail_labels(raw_labels: str) -> list[str]:
    """Faz parse da lista dentro de X-GM-LABELS (...) preservando aspas e escapes."""
    text = (raw_labels or "").strip()
    if not text:
        return []
    tokens: list[str] = []
    idx = 0
    n = len(text)
    while idx < n:
        while idx < n and text[idx].isspace():
            idx += 1
        if idx >= n:
            break
        if text[idx] == '"':
            idx += 1
            buf: list[str] = []
            while idx < n:
                c = text[idx]
                if c == "\\" and idx + 1 < n:
                    buf.append(text[idx + 1])
                    idx += 2
                    continue
                if c == '"':
                    idx += 1
                    break
                buf.append(c)
                idx += 1
            tokens.append(decode_imap_utf7("".join(buf)))
        else:
            start = idx
            while idx < n and not text[idx].isspace():
                idx += 1
            tok = text[start:idx]
            if tok.startswith("\\\\"):
                tok = "\\" + tok[2:]
            tokens.append(decode_imap_utf7(tok))
    return [t for t in tokens if t]


def imap_flags_to_jmap_keywords(flags: set[str]) -> dict[str, bool]:
    """Converte flags IMAP para keywords JMAP RFC 8621."""
    lowered = {f.strip().lower() for f in flags if f.strip()}
    keywords: dict[str, bool] = {}
    if "\\seen" in lowered:
        keywords["$seen"] = True
    if "\\flagged" in lowered:
        keywords["$flagged"] = True
    if "\\answered" in lowered:
        keywords["$answered"] = True
    if "\\draft" in lowered:
        keywords["$draft"] = True
    if "$forwarded" in lowered:
        keywords["$forwarded"] = True
    return keywords


def imap_internaldate_to_iso(internaldate: bytes | str | None) -> str | None:
    """Converte INTERNALDATE IMAP (ex.: 08-Dec-2026 12:34:56 +0000) para ISO-8601 UTC."""
    if not internaldate:
        return None
    raw_bytes = internaldate.encode("ascii", errors="ignore") if isinstance(internaldate, str) else internaldate
    try:
        parsed_tuple = imaplib.Internaldate2tuple(b'INTERNALDATE "' + raw_bytes + b'"')
        if parsed_tuple:
            ts = imaplib.Time2Internaldate(parsed_tuple)  # valida formato
            _ = ts
            import time as _time

            epoch = _time.mktime(parsed_tuple)
            dt_obj = datetime.fromtimestamp(epoch, tz=UTC)
            return dt_obj.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        pass
    try:
        dt_parsed = email_stdlib.utils.parsedate_to_datetime(raw_bytes.decode("ascii", errors="ignore"))
        if dt_parsed.tzinfo is None:
            dt_parsed = dt_parsed.replace(tzinfo=UTC)
        return dt_parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def _extract_subject_and_msgid(raw_rfc822: bytes) -> tuple[str | None, str | None]:
    try:
        header_end = raw_rfc822.find(b"\r\n\r\n")
        if header_end == -1:
            header_end = raw_rfc822.find(b"\n\n")
        head_bytes = raw_rfc822[:header_end] if header_end != -1 else raw_rfc822[:16384]
        msg = email_stdlib.message_from_bytes(head_bytes)
        raw_subj = msg.get("Subject")
        subj: str | None = None
        if raw_subj:
            subj = str(make_header(decode_header(raw_subj))).strip()[:480] or None
        raw_mid = msg.get("Message-ID")
        mid = raw_mid.strip()[:500] if raw_mid else None
        return subj, mid
    except Exception:
        return None, None


def _quote_imap_mailbox(mailbox_name: str) -> str:
    escaped = mailbox_name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _open_imap_connection(
    host: str,
    port: int,
    security: str,
    email_addr: str,
    password: str,
) -> imaplib.IMAP4:
    ctx = ssl.create_default_context()
    effective_password = normalize_imap_password(host, password)
    try:
        if security == "starttls":
            conn: imaplib.IMAP4 = imaplib.IMAP4(host, port, timeout=25)
            conn.starttls(ssl_context=ctx)
        else:
            conn = imaplib.IMAP4_SSL(host, port, ssl_context=ctx, timeout=25)
        typ, _ = conn.login(email_addr, effective_password)
        if typ != "OK":
            raise AppException(
                message=_build_imap_auth_error_message(host),
                status_code=422,
                code="TOOLBOX_IMAP_AUTH_FAILED",
            )
        return conn
    except AppException:
        raise
    except imaplib.IMAP4.error as exc:
        raise AppException(
            message=_build_imap_auth_error_message(host, str(exc)),
            status_code=422,
            code="TOOLBOX_IMAP_AUTH_FAILED",
        ) from exc
    except OSError as exc:
        raise AppException(
            message=f"Não foi possível conectar ao servidor IMAP {host}:{port}: {exc}",
            status_code=502,
            code="TOOLBOX_IMAP_UNREACHABLE",
        ) from exc


def _list_mailboxes_sync(conn: imaplib.IMAP4) -> tuple[list[dict[str, Any]], bool]:
    caps: set[str] = set()
    try:
        typ, cap_data = conn.capability()
        if typ == "OK" and cap_data:
            for item in cap_data:
                if isinstance(item, bytes):
                    caps.update(item.decode("ascii", errors="ignore").upper().split())
    except Exception:
        pass
    supports_gmail = "X-GM-EXT-1" in caps

    typ, lines = conn.list()
    if typ != "OK" or not lines:
        return [], supports_gmail

    parsed_boxes: list[dict[str, Any]] = []
    for raw_line in lines:
        if not isinstance(raw_line, bytes):
            continue
        line = raw_line.decode("utf-8", errors="replace").strip()
        match = _LIST_LINE_RE.match(line)
        if not match:
            continue
        attrs_raw = match.group("attrs") or ""
        attrs = {a.strip().lower() for a in attrs_raw.split() if a.strip()}
        name_token = (match.group("name") or "").strip()
        if name_token.startswith('"') and name_token.endswith('"') and len(name_token) >= 2:
            raw_name = name_token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        else:
            raw_name = name_token
        decoded_name = decode_imap_utf7(raw_name)
        role: str | None = None
        if "\\inbox" in attrs or decoded_name.lower() == "inbox":
            role = "inbox"
        elif "\\all" in attrs:
            role = "all"
        elif "\\sent" in attrs:
            role = "sent"
        elif "\\drafts" in attrs:
            role = "drafts"
        elif "\\trash" in attrs:
            role = "trash"
        elif "\\junk" in attrs:
            role = "junk"

        if "\\noselect" in attrs:
            continue

        msg_count: int | None = None
        try:
            st_typ, st_data = conn.status(_quote_imap_mailbox(raw_name), "(MESSAGES)")
            if st_typ == "OK" and st_data and isinstance(st_data[0], bytes):
                m_cnt = _STATUS_MESSAGES_RE.search(st_data[0])
                if m_cnt:
                    msg_count = int(m_cnt.group(1))
        except Exception:
            msg_count = None

        parsed_boxes.append(
            {
                "raw_name": raw_name,
                "name": decoded_name,
                "role": role,
                "attrs": attrs,
                "messages_total": msg_count,
            }
        )
    return parsed_boxes, supports_gmail


def _test_and_list_sync(
    host: str,
    port: int,
    security: str,
    email_addr: str,
    password: str,
) -> tuple[list[ToolboxFolderInfo], int, bool]:
    conn = _open_imap_connection(host, port, security, email_addr, password)
    try:
        boxes, supports_gmail = _list_mailboxes_sync(conn)
        folders: list[ToolboxFolderInfo] = []
        all_count: int | None = None
        non_all_sum = 0
        for box in boxes:
            role = box.get("role")
            total = box.get("messages_total")
            if role == "all" and isinstance(total, int):
                all_count = total
            elif role not in ("trash", "junk") and isinstance(total, int):
                non_all_sum += total
            if role == "all":
                continue
            folders.append(
                ToolboxFolderInfo(
                    id=str(box["raw_name"]),
                    name=str(box["name"]),
                    role=str(role) if role else None,
                    messages_total=total,
                )
            )
        estimated = all_count if all_count is not None else non_all_sum
        return folders, int(estimated), supports_gmail
    finally:
        try:
            conn.logout()
        except Exception:
            pass


async def test_and_list_imap_folders(
    *,
    host: str,
    port: int,
    security: str,
    email_addr: str,
    password: str,
) -> tuple[list[ToolboxFolderInfo], int, bool]:
    """Testa conexão IMAP e retorna pastas e estimativa total de mensagens."""
    return await asyncio.to_thread(
        _test_and_list_sync,
        host,
        port,
        security,
        email_addr,
        password,
    )


def _map_gmail_labels_to_targets(
    labels: list[str],
    *,
    include_trash_spam: bool,
) -> tuple[list[str], list[str], dict[str, bool], bool]:
    """Traduz X-GM-LABELS para `(system_roles, custom_labels, extra_keywords, should_skip)`."""
    system_roles: list[str] = []
    custom_labels: list[str] = []
    extra_keywords: dict[str, bool] = {}
    is_trash_or_spam = False

    for raw_lbl in labels:
        lbl = raw_lbl.strip()
        if not lbl:
            continue
        low = lbl.lower()
        if low in ("\\trash", "\\bin"):
            is_trash_or_spam = True
            if "trash" not in system_roles:
                system_roles.append("trash")
            continue
        if low in ("\\junk", "\\spam"):
            is_trash_or_spam = True
            if "junk" not in system_roles:
                system_roles.append("junk")
            continue
        if low == "\\starred":
            extra_keywords["$flagged"] = True
            continue
        if low == "\\inbox":
            if "inbox" not in system_roles:
                system_roles.append("inbox")
            continue
        if low == "\\sent":
            if "sent" not in system_roles:
                system_roles.append("sent")
            continue
        if low in ("\\draft", "\\drafts"):
            if "drafts" not in system_roles:
                system_roles.append("drafts")
            extra_keywords["$draft"] = True
            continue
        if low in _IGNORED_GMAIL_SYSTEM_LABELS or low.startswith("category_") or low.startswith("\\"):
            continue
        if lbl not in custom_labels:
            custom_labels.append(lbl)

    if is_trash_or_spam and not include_trash_spam:
        return system_roles, custom_labels, extra_keywords, True

    if not system_roles and not custom_labels:
        system_roles.append("archive")
    elif (
        "inbox" not in system_roles
        and "sent" not in system_roles
        and "drafts" not in system_roles
        and "trash" not in system_roles
        and "junk" not in system_roles
    ):
        # Mensagem arquivada com marcadores customizados também pertence a Arquivo
        system_roles.append("archive")

    return system_roles, custom_labels, extra_keywords, False


def _build_since_criteria(since_date: str | None) -> str:
    if not since_date:
        return "ALL"
    try:
        dt_obj = datetime.strptime(since_date, "%Y-%m-%d")
        months = [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ]
        return f'SINCE "{dt_obj.day:02d}-{months[dt_obj.month - 1]}-{dt_obj.year}"'
    except ValueError:
        return "ALL"


def _parse_metadata_item(meta_bytes: bytes) -> dict[str, Any]:
    uid_m = _UID_RE.search(meta_bytes)
    size_m = _SIZE_RE.search(meta_bytes)
    msgid_m = _MSGID_RE.search(meta_bytes)
    date_m = _INTERNALDATE_RE.search(meta_bytes)
    flags_m = _FLAGS_RE.search(meta_bytes)
    labels_m = _LABELS_RE.search(meta_bytes)

    flags_raw = flags_m.group(1).decode("utf-8", errors="ignore") if flags_m else ""
    flags_set = {f.strip() for f in flags_raw.split() if f.strip()}
    labels_raw = labels_m.group(1).decode("utf-8", errors="replace") if labels_m else ""
    labels = parse_gmail_labels(labels_raw) if labels_m else []

    return {
        "uid": int(uid_m.group(1)) if uid_m else 0,
        "size": int(size_m.group(1)) if size_m else 0,
        "gm_msgid": msgid_m.group(1).decode("ascii") if msgid_m else None,
        "internaldate": date_m.group(1).decode("ascii", errors="ignore") if date_m else None,
        "flags": flags_set,
        "labels": labels,
    }


def _fetch_imap_batch_sync(
    *,
    host: str,
    port: int,
    security: str,
    email_addr: str,
    password: str,
    options: ToolboxMailImportOptions,
    cursor: dict[str, Any],
    already_imported_keys: set[str],
    batch_limit: int,
) -> dict[str, Any]:
    conn = _open_imap_connection(host, port, security, email_addr, password)
    try:
        boxes, supports_gmail = _list_mailboxes_sync(conn)
        criteria = _build_since_criteria(options.since_date)
        selected_set = {lbl.strip().lower() for lbl in (options.selected_labels or []) if lbl.strip()}
        max_bytes = options.max_message_mb * 1024 * 1024

        all_box = next((b for b in boxes if b.get("role") == "all"), None)
        if supports_gmail and all_box is not None:
            typ, _ = conn.select(_quote_imap_mailbox(all_box["raw_name"]), readonly=True)
            if typ != "OK":
                raise AppException(
                    message=f"Não foi possível abrir a pasta '{all_box['name']}' no IMAP.",
                    status_code=502,
                )
            s_typ, s_data = conn.uid("SEARCH", criteria)
            if s_typ != "OK":
                return {"items": [], "cursor": cursor, "done": True, "total_discovered": 0, "current_folder": all_box["name"]}
            all_uids = [int(u) for u in (s_data[0] or b"").split() if u.isdigit()]
            all_uids.sort()
            last_uid = int(cursor.get("last_uid") or 0)
            pending_uids = [u for u in all_uids if u > last_uid]
            total_discovered = len(all_uids)

            fetched: list[FetchedEmail] = []
            new_last_uid = last_uid
            # Lê metadados em blocos de 150 até coletar batch_limit mensagens novas
            chunk_idx = 0
            while chunk_idx < len(pending_uids) and len(fetched) < batch_limit:
                uid_slice = pending_uids[chunk_idx : chunk_idx + 150]
                chunk_idx += 150
                uid_range = ",".join(str(u) for u in uid_slice)
                f_typ, f_data = conn.uid(
                    "FETCH",
                    uid_range,
                    "(UID FLAGS INTERNALDATE RFC822.SIZE X-GM-MSGID X-GM-LABELS)",
                )
                if f_typ != "OK" or not f_data:
                    continue

                parsed_metas: list[dict[str, Any]] = []
                for entry in f_data:
                    raw_meta = entry[0] if isinstance(entry, tuple) else entry
                    if isinstance(raw_meta, bytes):
                        meta = _parse_metadata_item(raw_meta)
                        if meta["uid"] > 0:
                            parsed_metas.append(meta)
                parsed_metas.sort(key=lambda m: m["uid"])

                for meta in parsed_metas:
                    uid = int(meta["uid"])
                    new_last_uid = max(new_last_uid, uid)
                    gm_id = meta.get("gm_msgid")
                    ext_key = f"gm:{gm_id}" if gm_id else f"imap_all:{uid}"
                    if ext_key in already_imported_keys:
                        continue

                    sys_roles, custom_labels, extra_kw, should_skip = _map_gmail_labels_to_targets(
                        meta.get("labels") or [],
                        include_trash_spam=options.include_trash_spam,
                    )
                    if should_skip:
                        continue
                    if selected_set:
                        candidate_names = {r.lower() for r in sys_roles} | {c.lower() for c in custom_labels}
                        if not (candidate_names & selected_set):
                            continue

                    size_bytes = int(meta.get("size") or 0)
                    keywords = {**imap_flags_to_jmap_keywords(meta.get("flags") or set()), **extra_kw}
                    received_at = imap_internaldate_to_iso(meta.get("internaldate"))
                    folder_display = custom_labels[0] if custom_labels else (sys_roles[0] if sys_roles else "Arquivo")

                    if size_bytes > max_bytes:
                        fetched.append(
                            FetchedEmail(
                                external_key=ext_key,
                                raw_rfc822=b"",
                                size_bytes=size_bytes,
                                received_at=received_at,
                                keywords=keywords,
                                system_roles=sys_roles,
                                custom_labels=custom_labels,
                                folder_label=folder_display,
                            )
                        )
                    else:
                        b_typ, b_data = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
                        raw_msg = b""
                        if b_typ == "OK" and b_data:
                            for part in b_data:
                                if isinstance(part, tuple) and isinstance(part[1], bytes):
                                    raw_msg = part[1]
                                    break
                        subj, mid_hdr = _extract_subject_and_msgid(raw_msg)
                        fetched.append(
                            FetchedEmail(
                                external_key=ext_key,
                                raw_rfc822=raw_msg,
                                size_bytes=len(raw_msg) or size_bytes,
                                received_at=received_at,
                                keywords=keywords,
                                system_roles=sys_roles,
                                custom_labels=custom_labels,
                                folder_label=folder_display,
                                message_id_header=mid_hdr,
                                subject=subj,
                            )
                        )

                    if len(fetched) >= batch_limit:
                        break

            done = new_last_uid >= (all_uids[-1] if all_uids else 0)
            return {
                "items": fetched,
                "cursor": {"mode": "gmail_all", "last_uid": new_last_uid},
                "done": done,
                "total_discovered": total_discovered,
                "current_folder": all_box["name"],
            }

        # Fallback genérico IMAP (pasta a pasta)
        target_boxes = [
            b
            for b in boxes
            if b.get("role") != "all"
            and (options.include_trash_spam or b.get("role") not in ("trash", "junk"))
        ]
        if selected_set:
            target_boxes = [
                b
                for b in target_boxes
                if str(b.get("name") or "").lower() in selected_set
                or str(b.get("role") or "").lower() in selected_set
            ]

        folder_idx = int(cursor.get("folder_idx") or 0)
        last_uid = int(cursor.get("last_uid") or 0)
        total_discovered = sum(int(b.get("messages_total") or 0) for b in target_boxes)
        fetched = []
        current_folder_name: str | None = None

        while folder_idx < len(target_boxes) and len(fetched) < batch_limit:
            box = target_boxes[folder_idx]
            current_folder_name = str(box["name"])
            typ, _ = conn.select(_quote_imap_mailbox(box["raw_name"]), readonly=True)
            if typ != "OK":
                folder_idx += 1
                last_uid = 0
                continue
            s_typ, s_data = conn.uid("SEARCH", criteria)
            uids = sorted(int(u) for u in (s_data[0] or b"").split() if u.isdigit()) if s_typ == "OK" else []
            pending = [u for u in uids if u > last_uid]
            if not pending:
                folder_idx += 1
                last_uid = 0
                continue

            for uid in pending:
                last_uid = uid
                f_typ, f_data = conn.uid("FETCH", str(uid), "(FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID SUBJECT)])")
                if f_typ != "OK" or not f_data:
                    continue
                meta_bytes = f_data[0][0] if isinstance(f_data[0], tuple) else (f_data[0] if isinstance(f_data[0], bytes) else b"")
                hdr_bytes = f_data[0][1] if isinstance(f_data[0], tuple) and isinstance(f_data[0][1], bytes) else b""
                meta = _parse_metadata_item(meta_bytes)
                subj, mid_hdr = _extract_subject_and_msgid(hdr_bytes)
                ext_key = (
                    f"mid:{hashlib.sha256(mid_hdr.encode('utf-8')).hexdigest()[:32]}"
                    if mid_hdr
                    else f"imap:{box['raw_name']}:{uid}"
                )
                if ext_key in already_imported_keys:
                    continue

                size_bytes = int(meta.get("size") or 0)
                keywords = imap_flags_to_jmap_keywords(meta.get("flags") or set())
                received_at = imap_internaldate_to_iso(meta.get("internaldate"))
                role = box.get("role")
                sys_roles = [str(role)] if role in ("inbox", "sent", "drafts", "trash", "junk", "archive") else []
                custom_labels = [] if sys_roles else [str(box["name"])]

                if size_bytes > max_bytes:
                    fetched.append(
                        FetchedEmail(
                            external_key=ext_key,
                            raw_rfc822=b"",
                            size_bytes=size_bytes,
                            received_at=received_at,
                            keywords=keywords,
                            system_roles=sys_roles,
                            custom_labels=custom_labels,
                            folder_label=str(box["name"]),
                            message_id_header=mid_hdr,
                            subject=subj,
                        )
                    )
                else:
                    b_typ, b_data = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
                    raw_msg = b""
                    if b_typ == "OK" and b_data:
                        for part in b_data:
                            if isinstance(part, tuple) and isinstance(part[1], bytes):
                                raw_msg = part[1]
                                break
                    fetched.append(
                        FetchedEmail(
                            external_key=ext_key,
                            raw_rfc822=raw_msg,
                            size_bytes=len(raw_msg) or size_bytes,
                            received_at=received_at,
                            keywords=keywords,
                            system_roles=sys_roles,
                            custom_labels=custom_labels,
                            folder_label=str(box["name"]),
                            message_id_header=mid_hdr,
                            subject=subj,
                        )
                    )
                if len(fetched) >= batch_limit:
                    break

            if last_uid >= (uids[-1] if uids else 0):
                folder_idx += 1
                last_uid = 0

        done = folder_idx >= len(target_boxes)
        return {
            "items": fetched,
            "cursor": {"mode": "generic", "folder_idx": folder_idx, "last_uid": last_uid},
            "done": done,
            "total_discovered": total_discovered,
            "current_folder": current_folder_name,
        }
    finally:
        try:
            conn.logout()
        except Exception:
            pass


async def fetch_imap_batch(
    *,
    host: str,
    port: int,
    security: str,
    email_addr: str,
    password: str,
    options: ToolboxMailImportOptions,
    cursor: dict[str, Any],
    already_imported_keys: set[str],
    batch_limit: int = 40,
) -> dict[str, Any]:
    """Busca o próximo lote de mensagens via IMAP em thread separada."""
    return await asyncio.to_thread(
        _fetch_imap_batch_sync,
        host=host,
        port=port,
        security=security,
        email_addr=email_addr,
        password=password,
        options=options,
        cursor=cursor,
        already_imported_keys=already_imported_keys,
        batch_limit=batch_limit,
    )
