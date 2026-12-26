import hashlib
import html
import mimetypes
import re
import secrets
import urllib.parse
import uuid
from datetime import UTC, timedelta
from pathlib import Path

from fastapi import Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.core_io import (
    TEXT_EDITABLE_EXTENSIONS,
    _sync_file_person_links_internal,
    _utcnow,
    build_efficient_file_response,
    build_zip_archive_bytes,
    get_stored_file,
    is_text_editable_file,
    map_file_to_response,
    read_bytes,
    sanitize_filename,
    upload_workspace_file,
)
from src.slices.storage.folders_acl import create_text_file, resolve_folder_permissions
from src.slices.storage.models import StorageFilePersonLink, StorageFolder, StorageShareLink, StoredFile
from src.slices.storage.schemas import (
    StorageFilePersonLinkInput,
    StoragePublicShareInfoResponse,
    StorageQuickShareResponse,
    StorageQuickShareTextRequest,
    StorageShareLinkCreateRequest,
    StorageShareLinkResponse,
    StorageShareLinkUpdateRequest,
    StorageTextFileCreateRequest,
    StoredFileResponse,
)
from src.slices.workspaces.models import WorkspaceMember

# =============================================================================
# SHARE LINKS PÚBLICOS (LINKS CURTOS /s/{token} + VALIDADE, SENHA E LIMITE)
# =============================================================================

_SHORT_TOKEN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_QUICK_SHARE_FOLDER_NAME = "Envios Rápidos"
_GENERIC_CLIPBOARD_STEMS = frozenset({"image", "clipboard", "screenshot", "paste", "blob", "arquivo", "file"})
_SAFE_INLINE_IMAGE_OR_DOC_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/webp",
        "image/gif",
        "image/avif",
        "image/bmp",
        "image/x-icon",
        "application/pdf",
    }
)


def resolve_storage_public_origin(request: Request) -> str:
    """Resolve a origem pública (esquema + host) respeitando proxy reverso (Vite/nginx/Caddy)."""
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip() or "https"
    if fwd_host and fwd_host.split(":")[0].lower() not in ("api", "localhost", "127.0.0.1", "0.0.0.0"):
        return f"{fwd_proto}://{fwd_host}".rstrip("/")

    base_str = str(request.base_url).rstrip("/")
    parsed_host = (urllib.parse.urlparse(base_str).hostname or "").lower()
    if parsed_host in ("api", "localhost", "127.0.0.1", "0.0.0.0") and settings.FRONTEND_URL:
        fe_clean = settings.FRONTEND_URL.strip().rstrip("/")
        fe_host = (urllib.parse.urlparse(fe_clean).hostname or "").lower()
        if fe_host and fe_host not in ("localhost", "127.0.0.1", "0.0.0.0"):
            return fe_clean
    return base_str


def _hash_share_password(password: str) -> str:
    return hashlib.sha256(f"sf_share:{password.strip()}".encode()).hexdigest()


def _is_share_expired(link: StorageShareLink) -> bool:
    if not link.is_active:
        return True
    if link.expires_at:
        exp = link.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp < _utcnow():
            return True
    if link.max_downloads is not None and link.download_count >= link.max_downloads:
        return True
    return False


async def _generate_unique_share_token(session: AsyncSession, length: int = 6) -> str:
    for _ in range(10):
        candidate = "".join(secrets.choice(_SHORT_TOKEN_ALPHABET) for _ in range(length))
        exists = await session.scalar(
            select(StorageShareLink.id).where(StorageShareLink.token == candidate)
        )
        if not exists:
            return candidate
    for _ in range(10):
        candidate = "".join(secrets.choice(_SHORT_TOKEN_ALPHABET) for _ in range(8))
        exists = await session.scalar(
            select(StorageShareLink.id).where(StorageShareLink.token == candidate)
        )
        if not exists:
            return candidate
    return secrets.token_urlsafe(9)[:12]


def _serialize_share_link(link: StorageShareLink, base_url: str = "") -> StorageShareLinkResponse:
    target_name = "Item removido"
    target_type = "file"
    if link.file:
        target_name = link.file.filename
        target_type = "file"
    elif link.folder:
        target_name = link.folder.name
        target_type = "folder"

    clean_base = base_url.rstrip("/")
    share_url = f"{clean_base}/s/{link.token}" if clean_base else f"/s/{link.token}"

    return StorageShareLinkResponse(
        id=link.id,
        workspace_id=link.workspace_id,
        token=link.token,
        share_url=share_url,
        file_id=link.file_id,
        folder_id=link.folder_id,
        target_name=target_name,
        target_type=target_type,
        title=link.title,
        has_password=bool(link.password_hash),
        expires_at=link.expires_at,
        max_downloads=link.max_downloads,
        download_count=link.download_count,
        is_active=link.is_active,
        is_expired=_is_share_expired(link),
        created_by_name=link.creator.full_name if link.creator else None,
        created_at=link.created_at,
    )


async def ensure_quick_share_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> StorageFolder:
    """Retorna (ou cria de forma idempotente) a pasta `Compartilhados > Envios Rápidos` do workspace."""
    existing = await session.scalar(
        select(StorageFolder).where(
            StorageFolder.workspace_id == workspace_id,
            StorageFolder.scope == "shared",
            StorageFolder.parent_id.is_(None),
            StorageFolder.is_trashed.is_(False),
            func.lower(StorageFolder.name) == _QUICK_SHARE_FOLDER_NAME.lower(),
        )
    )
    if existing:
        return existing

    folder_slug = await generate_unique_slug(
        session,
        StorageFolder,
        raw_value=_QUICK_SHARE_FOLDER_NAME,
        scope_filters=[
            StorageFolder.workspace_id == workspace_id,
            StorageFolder.scope == "shared",
        ],
        fallback="envios-rapidos",
        max_length=160,
    )
    folder = StorageFolder(
        workspace_id=workspace_id,
        parent_id=None,
        scope="shared",
        owner_user_id=user_id,
        name=_QUICK_SHARE_FOLDER_NAME,
        slug=folder_slug,
        color="sky",
        description="Imagens, textos e arquivos compartilhados rapidamente pela barra superior (/s/...)",
        acl_rules={},
    )
    session.add(folder)
    await session.flush()
    return folder


def _normalize_quick_share_filename(filename: str | None, content_type: str | None) -> str:
    raw = (filename or "").strip()
    ct = (content_type or "").split(";")[0].strip().lower()
    inferred_ext = ""
    if ct:
        guessed_ext = mimetypes.guess_extension(ct) or ""
        if guessed_ext == ".jpe":
            guessed_ext = ".jpg"
        inferred_ext = guessed_ext

    path_obj = Path(raw) if raw else Path("clipboard")
    ext = path_obj.suffix.lower() or inferred_ext or ".bin"
    stem = path_obj.stem.lower()
    is_generic = (
        not raw
        or stem in _GENERIC_CLIPBOARD_STEMS
        or bool(re.match(r"^(image|pasted[-_ ]?image|screenshot|captura)[-_ ]?\d*$", stem))
    )
    if is_generic:
        stamp = _utcnow().strftime("%Y%m%d_%H%M%S")
        prefix = "captura" if ct.startswith("image/") else "envio"
        return f"{prefix}_{stamp}{ext}"
    return sanitize_filename(raw)


async def quick_share_uploaded_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    title: str | None = None,
    password: str | None = None,
    expires_in_hours: int | None = None,
    max_downloads: int | None = None,
    base_url: str = "",
) -> StorageQuickShareResponse:
    """Salva upload rápido (Ctrl+V ou arquivo) em `Compartilhados > Envios Rápidos` e gera link curto `/s/{token}`."""
    folder = await ensure_quick_share_folder(session=session, workspace_id=workspace_id, user_id=user.id)
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}
    perms = resolve_folder_permissions(folder, folders_by_id, user, membership, scope="shared")
    if not perms.can_upload or not perms.can_share:
        raise ForbiddenException(message="Você não possui permissão para criar envios rápidos neste workspace.")

    final_name = _normalize_quick_share_filename(filename, content_type)
    clean_title = title.strip() if title and title.strip() else None
    stored = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=user.id,
        filename=final_name,
        content_type=content_type or "application/octet-stream",
        data=data,
        category="quick_share",
        description=clean_title,
        folder_id=folder.id,
        scope="shared",
        deduplicate_module_checksum=False,
    )
    share = await create_share_link(
        session=session,
        workspace_id=workspace_id,
        user=user,
        req=StorageShareLinkCreateRequest(
            file_id=stored.id,
            title=clean_title,
            password=password,
            expires_in_hours=expires_in_hours,
            max_downloads=max_downloads,
        ),
        base_url=base_url,
    )
    return StorageQuickShareResponse(
        file=map_file_to_response(stored),
        share=share,
        folder_id=folder.id,
        folder_name=folder.name,
    )


async def quick_share_text_snippet(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageQuickShareTextRequest,
    base_url: str = "",
) -> StorageQuickShareResponse:
    """Salva texto/Markdown rápido em `Compartilhados > Envios Rápidos` e gera link curto `/s/{token}`."""
    folder = await ensure_quick_share_folder(session=session, workspace_id=workspace_id, user_id=user.id)
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}
    perms = resolve_folder_permissions(folder, folders_by_id, user, membership, scope="shared")
    if not perms.can_upload or not perms.can_share:
        raise ForbiddenException(message="Você não possui permissão para criar envios rápidos neste workspace.")

    fmt = (req.format or "md").strip().lower()
    default_ext = ".md" if fmt in ("md", "markdown") else ".txt"
    clean_title = req.title.strip() if req.title and req.title.strip() else None

    if req.filename and req.filename.strip():
        safe = sanitize_filename(req.filename.strip())
        if Path(safe).suffix.lower() not in TEXT_EDITABLE_EXTENSIONS:
            safe = f"{safe}{default_ext}"
        final_name = safe
    else:
        stamp = _utcnow().strftime("%Y%m%d_%H%M%S")
        final_name = f"nota_{stamp}{default_ext}"

    stored_resp = await create_text_file(
        session=session,
        workspace_id=workspace_id,
        user=user,
        membership=membership,
        req=StorageTextFileCreateRequest(
            filename=final_name,
            content=req.content,
            folder_id=folder.id,
            scope="shared",
            description=clean_title,
        ),
    )
    share = await create_share_link(
        session=session,
        workspace_id=workspace_id,
        user=user,
        req=StorageShareLinkCreateRequest(
            file_id=stored_resp.id,
            title=clean_title,
            password=req.password,
            expires_in_hours=req.expires_in_hours,
            max_downloads=req.max_downloads,
        ),
        base_url=base_url,
    )
    return StorageQuickShareResponse(
        file=stored_resp,
        share=share,
        folder_id=folder.id,
        folder_name=folder.name,
    )


def _format_human_bytes(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _apply_inline_markdown_format(escaped_line: str) -> str:
    line = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped_line)
    line = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", line)
    return line


def _render_safe_markdown_html(raw_text: str) -> str:
    """Converte texto/Markdown em HTML escapando 100% do conteúdo do usuário antes de formatar."""
    escaped = html.escape(raw_text.replace("\r\n", "\n"), quote=True)
    lines = escaped.split("\n")
    blocks: list[str] = []
    in_code = False
    code_lines: list[str] = []
    list_items: list[str] = []

    def _flush_list() -> None:
        if list_items:
            blocks.append("<ul>" + "".join(f"<li>{it}</li>" for it in list_items) + "</ul>")
            list_items.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            _flush_list()
            if in_code:
                blocks.append("<pre><code>" + "\n".join(code_lines) + "</code></pre>")
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if not stripped:
            _flush_list()
            continue
        if stripped in ("---", "***", "___"):
            _flush_list()
            blocks.append("<hr />")
            continue
        if line.startswith("### "):
            _flush_list()
            blocks.append(f"<h3>{_apply_inline_markdown_format(line[4:])}</h3>")
        elif line.startswith("## "):
            _flush_list()
            blocks.append(f"<h2>{_apply_inline_markdown_format(line[3:])}</h2>")
        elif line.startswith("# "):
            _flush_list()
            blocks.append(f"<h1>{_apply_inline_markdown_format(line[2:])}</h1>")
        elif line.startswith("&gt; "):
            _flush_list()
            blocks.append(f"<blockquote>{_apply_inline_markdown_format(line[5:])}</blockquote>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            list_items.append(_apply_inline_markdown_format(stripped[2:]))
        else:
            _flush_list()
            blocks.append(f"<p>{_apply_inline_markdown_format(line)}</p>")

    if in_code:
        blocks.append("<pre><code>" + "\n".join(code_lines) + "</code></pre>")
    _flush_list()
    return "\n".join(blocks) if blocks else "<p>(Arquivo vazio)</p>"


def _render_public_html_shell(
    *,
    title: str,
    description: str,
    body_html: str,
    status_code: int = 200,
    extra_headers: dict[str, str] | None = None,
) -> Response:
    safe_title = html.escape(title, quote=True)
    safe_desc = html.escape(description[:220], quote=True)
    doc = f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title}</title>
  <meta name="description" content="{safe_desc}" />
  <meta property="og:title" content="{safe_title}" />
  <meta property="og:description" content="{safe_desc}" />
  <meta property="og:type" content="article" />
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f8fafc; --card: #ffffff; --fg: #0f172a; --muted: #64748b;
      --border: #e2e8f0; --primary: #2563eb; --code-bg: #f1f5f9;
      --scrollbar-thumb: rgba(100, 116, 139, 0.3);
      --scrollbar-thumb-hover: rgba(100, 116, 139, 0.55);
      --scrollbar-thumb-active: rgba(100, 116, 139, 0.72);
    }}
    :root.light {{
      color-scheme: light;
    }}
    :root.dark {{
      color-scheme: dark;
      --bg: #0b1120; --card: #111827; --fg: #f8fafc; --muted: #94a3b8;
      --border: #1e293b; --primary: #3b82f6; --code-bg: #0f172a;
      --scrollbar-thumb: rgba(148, 163, 184, 0.34);
      --scrollbar-thumb-hover: rgba(148, 163, 184, 0.56);
      --scrollbar-thumb-active: rgba(148, 163, 184, 0.72);
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not(.light) {{
        color-scheme: dark;
        --bg: #0b1120; --card: #111827; --fg: #f8fafc; --muted: #94a3b8;
        --border: #1e293b; --primary: #3b82f6; --code-bg: #0f172a;
        --scrollbar-thumb: rgba(148, 163, 184, 0.34);
        --scrollbar-thumb-hover: rgba(148, 163, 184, 0.56);
        --scrollbar-thumb-active: rgba(148, 163, 184, 0.72);
      }}
    }}
    * {{ box-sizing: border-box; }}
    *::-webkit-scrollbar {{ width: 8px; height: 8px; }}
    *::-webkit-scrollbar-track {{ background: transparent; }}
    *::-webkit-scrollbar-thumb {{
      background-color: var(--scrollbar-thumb);
      border-radius: 9999px;
      border: 2px solid transparent;
      background-clip: content-box;
    }}
    *::-webkit-scrollbar-thumb:hover {{ background-color: var(--scrollbar-thumb-hover); }}
    *::-webkit-scrollbar-thumb:active {{ background-color: var(--scrollbar-thumb-active); }}
    *::-webkit-scrollbar-corner {{ background: transparent; }}
    *::-webkit-scrollbar-button {{ display: none; width: 0; height: 0; }}
    @supports not selector(::-webkit-scrollbar) {{
      * {{ scrollbar-width: thin; scrollbar-color: var(--scrollbar-thumb) transparent; }}
    }}
    body {{
      margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg); color: var(--fg); line-height: 1.6;
      min-height: 100vh; padding: 24px 16px;
    }}
    .wrap {{ max-width: 860px; margin: 0 auto; }}
    .card {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; overflow: hidden; box-shadow: 0 4px 24px rgba(0,0,0,0.06);
    }}
    .hdr {{
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 12px; padding: 14px 18px; border-bottom: 1px solid var(--border);
    }}
    .title {{ font-size: 15px; font-weight: 700; margin: 0; word-break: break-word; }}
    .meta {{ font-size: 12px; color: var(--muted); font-family: ui-monospace, monospace; margin-top: 2px; }}
    .actions {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
    .btn {{
      display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px;
      font-size: 12px; font-weight: 600; border-radius: 7px; border: 1px solid var(--border);
      background: var(--card); color: var(--fg); text-decoration: none; cursor: pointer;
    }}
    .btn:hover {{ border-color: var(--primary); color: var(--primary); }}
    .btn-primary {{ background: var(--primary); border-color: var(--primary); color: #fff; }}
    .btn-primary:hover {{ opacity: 0.92; color: #fff; }}
    .content {{ padding: 22px 24px; overflow-wrap: anywhere; }}
    .content h1, .content h2, .content h3 {{ margin-top: 1.1em; margin-bottom: 0.45em; line-height: 1.3; }}
    .content h1 {{ font-size: 1.5rem; margin-top: 0; }}
    .content pre {{
      background: var(--code-bg); border: 1px solid var(--border); border-radius: 8px;
      padding: 14px; overflow-x: auto; font-size: 13px; white-space: pre-wrap; word-break: break-word;
    }}
    .content code {{
      background: var(--code-bg); padding: 2px 5px; border-radius: 4px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.9em;
    }}
    .content pre code {{ background: transparent; padding: 0; }}
    .content blockquote {{
      margin: 12px 0; padding: 6px 14px; border-left: 3px solid var(--primary);
      color: var(--muted);
    }}
    .content ul {{ padding-left: 20px; }}
    .input {{
      width: 100%; max-width: 320px; height: 38px; padding: 0 12px; border-radius: 7px;
      border: 1px solid var(--border); background: var(--bg); color: var(--fg); font-size: 14px;
    }}
    .err {{ color: #dc2626; font-size: 13px; font-weight: 600; margin-bottom: 10px; }}
  </style>
  <script>
    (function(){{try{{var p=localStorage.getItem("softforge_color_mode_v1");var d=document.documentElement;if(p==="dark"){{d.classList.add("dark");d.style.colorScheme="dark";}}else if(p==="light"){{d.classList.add("light");d.style.colorScheme="light";}}}}catch(e){{}}}})();
  </script>
</head>
<body>
  <div class="wrap">{body_html}</div>
</body>
</html>"""
    headers = {
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:",
        "Cache-Control": "no-store",
    }
    if extra_headers:
        headers.update(extra_headers)
    return Response(content=doc, status_code=status_code, media_type="text/html; charset=utf-8", headers=headers)


async def render_public_short_share(
    session: AsyncSession,
    token: str,
    request: Request,
    *,
    password: str | None = None,
    raw: bool = False,
    download: bool = False,
    thumb: bool = False,
) -> Response:
    """Resolve `/s/{token}` servindo mídias inline, página leitora de texto/Markdown ou download seguro."""
    clean_token = token.strip()
    stmt = select(StorageShareLink).where(StorageShareLink.token == clean_token)
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link or (link.file and link.file.is_trashed) or (link.folder and link.folder.is_trashed):
        return _render_public_html_shell(
            title="Link não encontrado",
            description="Link inválido ou arquivo removido.",
            status_code=404,
            body_html='<div class="card"><div class="content"><h1>404 · Link não encontrado</h1><p>Este link não existe ou o arquivo foi movido para a lixeira.</p></div></div>',
        )

    if _is_share_expired(link):
        return _render_public_html_shell(
            title="Link expirado",
            description="Este link de compartilhamento expirou ou atingiu o limite de downloads.",
            status_code=410,
            body_html='<div class="card"><div class="content"><h1>Link expirado</h1><p>Este link de compartilhamento expirou ou atingiu o limite máximo de acessos.</p></div></div>',
        )

    if link.password_hash:
        is_valid = bool(password and _hash_share_password(password) == link.password_hash)
        if not is_valid:
            err_html = '<div class="err">Senha incorreta. Tente novamente.</div>' if password is not None else ""
            safe_tok = html.escape(str(link.token), quote=True)
            form_html = f"""
            <div class="card">
              <div class="hdr">
                <div>
                  <h1 class="title">{html.escape(link.title or (link.file.filename if link.file else link.folder.name if link.folder else "Conteúdo protegido"))}</h1>
                  <div class="meta">Acesso protegido por senha</div>
                </div>
              </div>
              <div class="content">
                {err_html}
                <form method="POST" action="/s/{safe_tok}" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
                  <input class="input" type="password" name="password" placeholder="Digite a senha de acesso" required autofocus />
                  <button class="btn btn-primary" type="submit">Desbloquear</button>
                </form>
              </div>
            </div>
            """
            return _render_public_html_shell(
                title="Conteúdo protegido por senha",
                description="Digite a senha para visualizar ou baixar.",
                status_code=401 if password is not None else 200,
                body_html=form_html,
            )

    range_hdr = (request.headers.get("range") or "").strip().lower()
    is_initial_range = not range_hdr or range_hdr.startswith("bytes=0-")
    if request.method != "HEAD" and is_initial_range:
        link.download_count += 1
        session.add(link)
        await session.commit()

    if link.folder:
        zip_bytes = await build_zip_archive_bytes(
            session=session,
            workspace_id=link.workspace_id,
            file_ids=[],
            folder_ids=[link.folder.id],
        )
        safe_zip = urllib.parse.quote(f"{sanitize_filename(link.folder.name)}.zip")
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{safe_zip}"},
        )

    if not link.file:
        return _render_public_html_shell(
            title="Arquivo não encontrado",
            description="Arquivo indisponível.",
            status_code=404,
            body_html='<div class="card"><div class="content"><h1>Arquivo indisponível</h1></div></div>',
        )

    st_file = link.file
    if not thumb or download or raw:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        st_file = await ensure_file_local_hydrated(session, st_file, touch_access=True)
    safe_disp_name = urllib.parse.quote(st_file.filename or "arquivo")
    base_ct = (st_file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    is_html_or_svg = base_ct in ("text/html", "image/svg+xml") or Path(st_file.filename or "").suffix.lower() in (".html", ".htm", ".svg")

    if download:
        return build_efficient_file_response(
            request,
            st_file,
            disposition="attachment",
            cache_control="public, max-age=3600",
        )

    if raw and (is_text_editable_file(st_file.filename, st_file.content_type) or is_html_or_svg):
        raw_bytes = read_bytes(st_file.storage_path)
        return Response(
            content=raw_bytes,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{safe_disp_name}",
                "Content-Security-Policy": "default-src 'none'",
            },
        )

    is_safe_inline_media = not is_html_or_svg and (
        base_ct in _SAFE_INLINE_IMAGE_OR_DOC_TYPES
        or base_ct.startswith("video/")
        or base_ct.startswith("audio/")
    )
    if is_safe_inline_media:
        return build_efficient_file_response(
            request,
            st_file,
            thumb=thumb,
            disposition="inline",
            cache_control="public, max-age=3600",
            extra_headers={
                "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; media-src 'self'; object-src 'self'; style-src 'unsafe-inline'"
            },
        )

    if is_text_editable_file(st_file.filename, st_file.content_type) or is_html_or_svg:
        raw_bytes = read_bytes(st_file.storage_path)
        text_body = raw_bytes.decode("utf-8", errors="replace")
        ext = Path(st_file.filename or "").suffix.lower()
        is_markdown = (ext in (".md", ".markdown") or base_ct == "text/markdown") and not is_html_or_svg
        rendered_content = (
            _render_safe_markdown_html(text_body)
            if is_markdown
            else f"<pre><code>{html.escape(text_body, quote=True)}</code></pre>"
        )
        encoded_pw = urllib.parse.quote(password, safe="") if password else ""
        pw_suffix = html.escape(f"&password={encoded_pw}", quote=True) if encoded_pw else ""
        pw_query = html.escape(f"?password={encoded_pw}", quote=True) if encoded_pw else ""
        display_title = link.title or st_file.filename
        safe_tok = html.escape(str(link.token), quote=True)
        body_html = f"""
        <article class="card">
          <header class="hdr">
            <div>
              <h1 class="title">{html.escape(display_title)}</h1>
              <div class="meta">{html.escape(st_file.filename)} · {_format_human_bytes(st_file.file_size_bytes)}</div>
            </div>
            <div class="actions">
              <button type="button" id="copy-btn" class="btn btn-primary" onclick="(function(){{var el=document.getElementById('raw-source');if(el&&navigator.clipboard){{navigator.clipboard.writeText(el.value).then(function(){{var b=document.getElementById('copy-btn');if(b){{b.textContent='Copiado!';setTimeout(function(){{b.textContent='Copiar Texto';}},2000);}}}});}}}})()">Copiar Texto</button>
              <a class="btn" href="/s/{safe_tok}/raw{pw_query}">Raw</a>
              <a class="btn" href="/s/{safe_tok}?download=1{pw_suffix}">Baixar</a>
            </div>
          </header>
          <div class="content">{rendered_content}</div>
          <textarea id="raw-source" hidden readonly>{html.escape(text_body)}</textarea>
        </article>
        """
        preview_desc = " ".join(text_body.split())[:180] or st_file.filename
        return _render_public_html_shell(
            title=display_title,
            description=preview_desc,
            body_html=body_html,
        )

    # Demais arquivos binários (.zip, .docx, .xlsx, etc.) -> página de download limpa
    encoded_pw = urllib.parse.quote(password, safe="") if password else ""
    pw_suffix = html.escape(f"&password={encoded_pw}", quote=True) if encoded_pw else ""
    safe_tok = html.escape(str(link.token), quote=True)
    display_title = link.title or st_file.filename
    body_html = f"""
    <div class="card">
      <div class="hdr">
        <div>
          <h1 class="title">{html.escape(display_title)}</h1>
          <div class="meta">{html.escape(st_file.filename)} · {_format_human_bytes(st_file.file_size_bytes)} · {html.escape(base_ct)}</div>
        </div>
        <div class="actions">
          <a class="btn btn-primary" href="/s/{safe_tok}?download=1{pw_suffix}">Baixar Arquivo</a>
        </div>
      </div>
      <div class="content">
        <p>Arquivo compartilhado via SoftForge Arquivos. Clique em <strong>Baixar Arquivo</strong> para salvar no seu dispositivo.</p>
      </div>
    </div>
    """
    return _render_public_html_shell(
        title=display_title,
        description=f"{st_file.filename} ({_format_human_bytes(st_file.file_size_bytes)})",
        body_html=body_html,
    )


async def create_share_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    req: StorageShareLinkCreateRequest,
    base_url: str = "",
) -> StorageShareLinkResponse:
    if not req.file_id and not req.folder_id:
        raise AppException(
            message="Informe file_id ou folder_id para gerar um link de compartilhamento.",
            status_code=400,
        )

    if req.file_id:
        fi = await get_stored_file(session, req.file_id)
        if fi.workspace_id != workspace_id:
            raise NotFoundException(message="Arquivo não encontrado neste workspace.")
    if req.folder_id:
        fl = await session.get(StorageFolder, req.folder_id)
        if not fl or fl.workspace_id != workspace_id:
            raise NotFoundException(message="Pasta não encontrada neste workspace.")

    token = await _generate_unique_share_token(session, length=6)
    expires_at = (
        _utcnow() + timedelta(hours=req.expires_in_hours)
        if req.expires_in_hours
        else None
    )
    pwd_hash = (
        _hash_share_password(req.password)
        if req.password and req.password.strip()
        else None
    )

    link = StorageShareLink(
        workspace_id=workspace_id,
        token=token,
        file_id=req.file_id,
        folder_id=req.folder_id,
        created_by_user_id=user.id,
        title=req.title.strip() if req.title else None,
        password_hash=pwd_hash,
        expires_at=expires_at,
        max_downloads=req.max_downloads,
        download_count=0,
        is_active=True,
    )
    session.add(link)
    await session.commit()
    await session.refresh(link)
    return _serialize_share_link(link, base_url=base_url)


async def list_share_links(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    base_url: str = "",
) -> list[StorageShareLinkResponse]:
    stmt = (
        select(StorageShareLink)
        .where(StorageShareLink.workspace_id == workspace_id)
        .order_by(StorageShareLink.created_at.desc())
    )
    res = await session.execute(stmt)
    links = list(res.scalars().all())
    return [_serialize_share_link(lk, base_url=base_url) for lk in links]


async def update_share_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    share_id: uuid.UUID,
    req: StorageShareLinkUpdateRequest,
    base_url: str = "",
) -> StorageShareLinkResponse:
    stmt = select(StorageShareLink).where(
        StorageShareLink.id == share_id,
        StorageShareLink.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento não encontrado.")

    if req.title is not None:
        link.title = req.title.strip() or None
    if req.clear_expiration:
        link.expires_at = None
    elif req.expires_in_hours is not None:
        link.expires_at = _utcnow() + timedelta(hours=req.expires_in_hours)

    if req.clear_password:
        link.password_hash = None
    elif req.password is not None and req.password.strip():
        link.password_hash = _hash_share_password(req.password)

    await session.commit()
    await session.refresh(link)
    return _serialize_share_link(link, base_url=base_url)


async def revoke_share_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    share_id: uuid.UUID,
) -> None:
    stmt = select(StorageShareLink).where(
        StorageShareLink.id == share_id,
        StorageShareLink.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento não encontrado.")
    await session.delete(link)
    await session.commit()


async def get_public_share_info(
    session: AsyncSession,
    token: str,
) -> StoragePublicShareInfoResponse:
    stmt = select(StorageShareLink).where(StorageShareLink.token == token.strip())
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento inválido ou inexistente.")

    target_name = "Item"
    target_type = "file"
    content_type = None
    size_bytes = None
    if link.file:
        target_name = link.file.filename
        target_type = "file"
        content_type = link.file.content_type
        size_bytes = link.file.file_size_bytes
    elif link.folder:
        target_name = link.folder.name
        target_type = "folder"
        content_type = "application/zip"

    return StoragePublicShareInfoResponse(
        token=link.token,
        title=link.title,
        target_name=target_name,
        target_type=target_type,
        content_type=content_type,
        file_size_bytes=size_bytes,
        has_password=bool(link.password_hash),
        expires_at=link.expires_at,
        max_downloads=link.max_downloads,
        download_count=link.download_count,
        is_expired=_is_share_expired(link),
    )


async def resolve_public_share_download(
    session: AsyncSession,
    token: str,
    password: str | None = None,
) -> tuple[bytes, str, str]:
    """Valida validade/senha do Share Link e retorna (bytes, media_type, filename)."""
    stmt = select(StorageShareLink).where(StorageShareLink.token == token.strip())
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento inválido ou inexistente.")

    if _is_share_expired(link):
        raise ForbiddenException(message="Este link de compartilhamento expirou ou atingiu o limite de downloads.")

    if link.password_hash:
        if not password or _hash_share_password(password) != link.password_hash:
            raise ForbiddenException(message="Senha de proteção inválida para este link de compartilhamento.")

    link.download_count += 1
    session.add(link)
    await session.commit()

    if link.file:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        await ensure_file_local_hydrated(session, link.file, touch_access=True)
        raw = read_bytes(link.file.storage_path)
        return raw, link.file.content_type, link.file.filename

    if link.folder:
        zip_bytes = await build_zip_archive_bytes(
            session=session,
            workspace_id=link.workspace_id,
            file_ids=[],
            folder_ids=[link.folder.id],
        )
        return zip_bytes, "application/zip", f"{sanitize_filename(link.folder.name)}.zip"

    raise NotFoundException(message="Conteúdo compartilhado não encontrado.")


# =============================================================================
# VÍNCULO BIDIRECIONAL N:N DE DOCUMENTOS / ARQUIVOS A PESSOAS (StorageFilePersonLink)
# =============================================================================


async def set_workspace_file_persons(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    links: list[StorageFilePersonLinkInput],
    user: User | None = None,
) -> StoredFile:
    """Define a lista completa de Pessoas vinculadas a um arquivo (preservando escopo e pasta)."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    await _sync_file_person_links_internal(
        session=session,
        workspace_id=workspace_id,
        file=file,
        links_input=links,
        user_id=user.id if user else None,
    )
    await session.commit()
    return await get_stored_file(session, file.id)


async def upsert_workspace_file_person_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    link_in: StorageFilePersonLinkInput,
    user: User | None = None,
) -> StoredFile:
    """Adiciona ou atualiza o vínculo de uma Pessoa específica com um documento."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    person = await session.scalar(
        select(PessoasPerson).where(
            PessoasPerson.id == link_in.person_id,
            PessoasPerson.workspace_id == workspace_id,
        )
    )
    if not person:
        raise NotFoundException(message="Pessoa não encontrada neste workspace.")

    existing = await session.scalar(
        select(StorageFilePersonLink).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file.id,
            StorageFilePersonLink.person_id == person.id,
        )
    )
    clean_role = link_in.role_label.strip() if link_in.role_label and link_in.role_label.strip() else None
    clean_notes = link_in.notes.strip() if link_in.notes and link_in.notes.strip() else None
    if existing:
        existing.role_label = clean_role
        existing.expires_at = link_in.expires_at
        existing.notes = clean_notes
        session.add(existing)
    else:
        session.add(
            StorageFilePersonLink(
                workspace_id=workspace_id,
                file_id=file.id,
                person_id=person.id,
                role_label=clean_role,
                expires_at=link_in.expires_at,
                notes=clean_notes,
                created_by_user_id=user.id if user else None,
            )
        )

    if file.scope == "module" and (not file.entity_type or file.entity_type == "general"):
        file.entity_type = "pessoas"
        file.entity_id = str(person.id)
        session.add(file)
    elif file.entity_type in ("pessoas", "person"):
        file.entity_id = str(person.id)
        session.add(file)

    await session.commit()
    return await get_stored_file(session, file.id)


async def remove_workspace_file_person_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    person_id: uuid.UUID,
) -> StoredFile:
    """Remove o vínculo entre uma Pessoa e um documento."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    existing = await session.scalar(
        select(StorageFilePersonLink).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file_id,
            StorageFilePersonLink.person_id == person_id,
        )
    )
    if existing:
        await session.delete(existing)
        await session.flush()
        session.expire(file, ["person_links"])

    remaining_res = await session.execute(
        select(StorageFilePersonLink.person_id).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file_id,
        )
    )
    remaining_pids = list(remaining_res.scalars().all())
    if not remaining_pids and file.entity_type in ("pessoas", "person"):
        file.entity_type = None
        file.entity_id = None
        session.add(file)
    elif remaining_pids and file.entity_type in ("pessoas", "person"):
        file.entity_id = str(remaining_pids[0])
        session.add(file)

    await session.commit()
    return await get_stored_file(session, file.id)


async def list_person_linked_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None = None,
) -> list[StoredFileResponse]:
    """Lista os documentos vinculados a uma Pessoa respeitando a privacidade de escopo (personal vs shared)."""
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}

    link_subq = select(StorageFilePersonLink.file_id).where(
        StorageFilePersonLink.workspace_id == workspace_id,
        StorageFilePersonLink.person_id == person_id,
    )
    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
            or_(
                StoredFile.id.in_(link_subq),
                (StoredFile.entity_type == "pessoas") & (StoredFile.entity_id == str(person_id)),
            ),
        )
        .order_by(func.coalesce(StoredFile.updated_at, StoredFile.created_at).desc(), StoredFile.created_at.desc())
    )
    res = await session.execute(stmt)
    files = list(res.scalars().all())

    out: list[StoredFileResponse] = []
    for fi in files:
        fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
        # Regra de Privacidade (Meus Arquivos vs Compartilhados):
        # Arquivos em Meus Arquivos (personal) só são visíveis ao dono do arquivo
        if fi_scope == "personal" and fi.uploaded_by_user_id != user.id and not user.is_superuser:
            continue
        if fi.folder_id:
            parent_fl = folders_by_id.get(fi.folder_id)
            if parent_fl:
                fl_p = resolve_folder_permissions(
                    parent_fl, folders_by_id, user, membership, scope=parent_fl.scope
                )
                if not fl_p.can_view:
                    continue
        out.append(map_file_to_response(fi))
    return out
