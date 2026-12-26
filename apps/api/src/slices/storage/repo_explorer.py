import hashlib
import io
import mimetypes
import os
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.storage.core_io import (
    get_local_storage_root,
    guess_text_content_type,
    is_spreadsheet_previewable_file,
    is_text_editable_file,
    sanitize_filename,
)
from src.slices.storage.schemas import (
    FolderEffectivePermissions,
    StorageRepoBreadcrumbItem,
    StorageRepoCreateFolderRequest,
    StorageRepoExplorerResponse,
    StorageRepoFileItem,
    StorageRepoFolderItem,
    StorageRepoRenameItemRequest,
    StorageRepoStats,
    StorageRepoTextResponse,
    StorageRepoTextSaveRequest,
    StorageRepoTreeNode,
    StorageRepoZipRequest,
    StorageSpreadsheetPreviewResponse,
)
from src.slices.storage.spreadsheet_parser import parse_spreadsheet_bytes

# =============================================================================
# SERVIDOR (REPO) — NAVEGADOR E GESTÃO DIRETA DE REPO_ROOT (DEFAULT /var/repo/)
# =============================================================================


def get_server_repo_display_root() -> str:
    """Retorna o prefixo de exibição do repositório de servidor (env > settings.REPO_ROOT > /var/repo)."""
    env_override = os.environ.get("STORAGE_SERVER_REPO_ROOT", "").strip()
    raw = env_override or (settings.REPO_ROOT or "").strip() or "/var/repo"
    normalized = raw.rstrip("/")
    return normalized or "/"


def get_server_repo_root() -> Path:
    """Retorna o diretório raiz físico do repositório de servidor (com fallback seguro em testes isolados)."""
    env_override = os.environ.get("STORAGE_SERVER_REPO_ROOT", "").strip()
    if env_override:
        p = Path(env_override).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    configured_root = (settings.REPO_ROOT or "").strip() or "/var/repo"
    target_root = Path(configured_root)
    if configured_root != "/var/repo":
        try:
            if target_root.exists() and target_root.is_dir() and os.access(target_root, os.R_OK):
                return target_root.resolve()
            if not target_root.exists():
                target_root.mkdir(parents=True, exist_ok=True)
                return target_root.resolve()
        except Exception:
            pass
    else:
        try:
            if target_root.exists() and target_root.is_dir() and os.access(target_root, os.R_OK | os.W_OK):
                return target_root.resolve()
        except Exception:
            pass

    fallback = (get_local_storage_root() / "_server_repo").resolve()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _normalize_repo_rel_path(rel_path: str | None) -> str:
    """Normaliza o caminho relativo dentro de /var/repo/ bloqueando qualquer tentativa de Path Traversal."""
    raw = (rel_path or "").strip().replace("\\", "/").strip("/")
    if not raw or raw == ".":
        return ""
    parts: list[str] = []
    for part in raw.split("/"):
        p = part.strip()
        if not p or p == ".":
            continue
        if p == ".." or "\x00" in p:
            raise AppException(
                message="Caminho inválido em /var/repo/ (Path Traversal bloqueado).",
                status_code=400,
            )
        parts.append(p)
    return "/".join(parts)


def _is_realpath_within_root(candidate_path: str, real_root: str, real_prefix: str) -> bool:
    real_cand = os.path.realpath(candidate_path)
    return real_cand == real_root or real_cand.startswith(real_prefix)


def resolve_server_repo_target(
    rel_path: str | None,
    must_exist: bool = True,
) -> tuple[Path, Path, str]:
    """Resolve e valida que o alvo pertence estritamente a /var/repo/ (inclusive symlinks internos)."""
    root = get_server_repo_root()
    clean_rel = _normalize_repo_rel_path(rel_path)
    display_root = get_server_repo_display_root()
    if not clean_rel:
        if must_exist and not root.exists():
            raise NotFoundException(message=f"Caminho '{display_root}/' não encontrado no servidor.")
        return root, root, ""

    root_str = os.path.normpath(str(root))
    root_prefix = root_str if root_str.endswith(os.sep) else root_str + os.sep
    norm_target = os.path.normpath(os.path.join(root_str, clean_rel))
    if not norm_target.startswith(root_prefix):
        raise AppException(
            message="Acesso fora de /var/repo/ bloqueado (Path Traversal protection).",
            status_code=400,
        )

    real_root = os.path.realpath(root_str)
    real_prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep
    try:
        if not _is_realpath_within_root(norm_target, real_root, real_prefix) or not _is_realpath_within_root(
            os.path.dirname(norm_target), real_root, real_prefix
        ):
            raise AppException(
                message="Acesso fora de /var/repo/ bloqueado (Path Traversal protection).",
                status_code=400,
            )
    except AppException:
        raise
    except Exception as exc:
        raise AppException(
            message="Caminho inválido em /var/repo/.",
            status_code=400,
        ) from exc

    lexical_target = Path(norm_target)
    if must_exist and not lexical_target.exists():
        raise NotFoundException(message=f"Caminho '{display_root}/{clean_rel}' não encontrado no servidor.")
    return root, lexical_target, clean_rel


def _format_repo_file_code(rel_path: str) -> str:
    """Gera código curto determinístico REPO-XXXX a partir do caminho relativo em /var/repo/."""
    digest = hashlib.sha256(rel_path.encode("utf-8")).hexdigest()[:4].upper()
    return f"REPO-{digest}"


def _build_repo_download_url(workspace_id: uuid.UUID, rel_path: str, mtime_ns: int = 0) -> str:
    from urllib.parse import quote

    encoded = quote(rel_path, safe="/")
    base = f"{settings.API_V1_STR}/workspaces/{workspace_id}/storage/repo/download?path={encoded}"
    if mtime_ns:
        return f"{base}&v={str(mtime_ns)[-8:]}"
    return base


def _scan_dir_immediate_counts(dir_path: Path) -> tuple[int, int, int]:
    """Retorna (subfolders_count, files_count, immediate_files_bytes) de forma ultra-rápida via os.scandir."""
    subfolders = 0
    files = 0
    total_bytes = 0
    try:
        with os.scandir(dir_path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=True):
                        subfolders += 1
                    elif entry.is_file(follow_symlinks=True):
                        files += 1
                        total_bytes += entry.stat(follow_symlinks=True).st_size
                except Exception:
                    continue
    except Exception:
        pass
    return subfolders, files, total_bytes


def _build_repo_file_item(
    workspace_id: uuid.UUID,
    rel_path: str,
    target_path: Path,
) -> StorageRepoFileItem:
    st = target_path.stat()
    filename = target_path.name
    guessed_ct = guess_text_content_type(filename) if is_text_editable_file(filename, None) else (mimetypes.guess_type(filename)[0] or "application/octet-stream")
    parent_rel = "/".join(rel_path.split("/")[:-1]) if "/" in rel_path else ""
    updated_dt = datetime.fromtimestamp(st.st_mtime, tz=UTC)
    display_root = get_server_repo_display_root()
    return StorageRepoFileItem(
        code=_format_repo_file_code(rel_path),
        name=filename,
        path=rel_path,
        parent_path=parent_rel,
        host_path=f"{display_root}/{rel_path}",
        content_type=guessed_ct,
        file_size_bytes=int(st.st_size),
        is_text_editable=is_text_editable_file(filename, guessed_ct),
        is_spreadsheet_previewable=is_spreadsheet_previewable_file(filename, guessed_ct),
        download_url=_build_repo_download_url(workspace_id, rel_path, int(st.st_mtime_ns)),
        updated_at=updated_dt,
    )


def get_server_repo_explorer(
    workspace_id: uuid.UUID,
    path: str = "",
    search: str | None = None,
    media_group: str | None = None,
) -> StorageRepoExplorerResponse:
    """Retorna a árvore de diretórios, breadcrumbs, subpastas e arquivos físicos de /var/repo/."""
    root, current_dir, clean_rel = resolve_server_repo_target(path, must_exist=True)
    if not current_dir.is_dir():
        raise AppException(message="O caminho informado em /var/repo/ não é uma pasta.", status_code=400)

    # Monta Breadcrumbs a partir de /var/repo
    breadcrumbs: list[StorageRepoBreadcrumbItem] = []
    if clean_rel:
        acc: list[str] = []
        for segment in clean_rel.split("/"):
            acc.append(segment)
            breadcrumbs.append(
                StorageRepoBreadcrumbItem(
                    name=segment,
                    path="/".join(acc),
                )
            )

    # Monta Árvore Lateral (raízes de /var/repo + nível 1 + ancestrais/filhos do caminho atual)
    tree_nodes: list[StorageRepoTreeNode] = []
    seen_tree_paths: set[str] = set()
    real_root = os.path.realpath(str(root))
    real_prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep

    def _add_children_to_tree(base_dir: Path, base_rel: str) -> list[tuple[Path, str]]:
        added: list[tuple[Path, str]] = []
        try:
            entries = sorted(
                os.scandir(base_dir),
                key=lambda e: e.name.lower(),
            )
        except Exception:
            return added

        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if not entry.is_dir(follow_symlinks=True):
                    continue
                if not _is_realpath_within_root(entry.path, real_root, real_prefix):
                    continue
                entry_path = Path(entry.path)
                rel = f"{base_rel}/{entry.name}" if base_rel else entry.name
                if rel in seen_tree_paths:
                    continue
                seen_tree_paths.add(rel)
                sub_cnt, f_cnt, _ = _scan_dir_immediate_counts(entry_path)
                tree_nodes.append(
                    StorageRepoTreeNode(
                        name=entry.name,
                        path=rel,
                        parent_path=base_rel or None,
                        subfolders_count=sub_cnt,
                        files_count=f_cnt,
                        is_symlink=entry.is_symlink(),
                    )
                )
                added.append((entry_path, rel))
            except Exception:
                continue
        return added

    top_dirs = _add_children_to_tree(root, "")
    for top_dir_path, top_rel in top_dirs:
        _add_children_to_tree(top_dir_path, top_rel)

    if clean_rel:
        chain_parts = clean_rel.split("/")
        curr_acc = ""
        for part in chain_parts:
            curr_acc = f"{curr_acc}/{part}" if curr_acc else part
            _, curr_p, _ = resolve_server_repo_target(curr_acc, must_exist=False)
            if curr_p.exists() and curr_p.is_dir():
                children_On_chain = _add_children_to_tree(curr_p, curr_acc)
                for ch_p, ch_rel in children_On_chain:
                    _add_children_to_tree(ch_p, ch_rel)

    q_term = search.strip().lower() if search and search.strip() else None
    m_group = media_group.strip().lower() if media_group and media_group.strip() else None

    def _matches_repo_file(file_item: StorageRepoFileItem) -> bool:
        if m_group:
            ct = (file_item.content_type or "").lower()
            if m_group == "image" and not ct.startswith("image/"):
                return False
            if m_group == "video" and not ct.startswith("video/"):
                return False
            if m_group == "audio" and not ct.startswith("audio/"):
                return False
            if m_group == "document" and not (
                ct.startswith("text/")
                or "pdf" in ct
                or "word" in ct
                or "vnd." in ct
                or "json" in ct
                or file_item.is_text_editable
                or file_item.is_spreadsheet_previewable
            ):
                return False
        if q_term:
            hay = f"{file_item.code} {file_item.name} {file_item.path}".lower()
            if q_term not in hay:
                return False
        return True

    out_folders: list[StorageRepoFolderItem] = []
    out_files: list[StorageRepoFileItem] = []
    current_total_bytes = 0

    display_root = get_server_repo_display_root()
    try:
        dir_entries = sorted(os.scandir(current_dir), key=lambda e: e.name.lower())
    except Exception:
        dir_entries = []

    for entry in dir_entries:
        if entry.name.startswith("."):
            continue
        try:
            if not _is_realpath_within_root(entry.path, real_root, real_prefix):
                continue
            entry_path = Path(entry.path)
            rel = f"{clean_rel}/{entry.name}" if clean_rel else entry.name
            if entry.is_dir(follow_symlinks=True):
                if q_term and q_term not in entry.name.lower() and q_term not in rel.lower():
                    continue
                sub_cnt, f_cnt, b_cnt = _scan_dir_immediate_counts(entry_path)
                st = entry.stat(follow_symlinks=True)
                out_folders.append(
                    StorageRepoFolderItem(
                        name=entry.name,
                        path=rel,
                        parent_path=clean_rel or None,
                        host_path=f"{display_root}/{rel}",
                        subfolders_count=sub_cnt,
                        files_count=f_cnt,
                        total_bytes=b_cnt,
                        is_symlink=entry.is_symlink(),
                        updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
                    )
                )
            elif entry.is_file(follow_symlinks=True):
                f_item = _build_repo_file_item(workspace_id, rel, entry_path)
                current_total_bytes += f_item.file_size_bytes
                if _matches_repo_file(f_item):
                    out_files.append(f_item)
        except Exception:
            continue

    out_files.sort(key=lambda item: (item.updated_at or datetime.min.replace(tzinfo=UTC)), reverse=True)

    return StorageRepoExplorerResponse(
        root_path=display_root,
        current_path=clean_rel,
        current_name=clean_rel.split("/")[-1] if clean_rel else f"Servidor ({display_root})",
        breadcrumbs=breadcrumbs,
        effective_permissions=FolderEffectivePermissions(
            can_view=True,
            can_upload=True,
            can_edit=True,
            can_delete=True,
            can_share=False,
            can_manage_acl=False,
        ),
        folder_tree=tree_nodes,
        folders=out_folders,
        files=out_files,
        stats=StorageRepoStats(
            root_path=display_root,
            top_folders_count=len(top_dirs),
            current_folders_count=len(out_folders),
            current_files_count=len(out_files),
            current_total_bytes=current_total_bytes,
        ),
    )


def create_server_repo_folder(
    req: StorageRepoCreateFolderRequest,
) -> StorageRepoFolderItem:
    """Cria uma nova pasta física dentro de /var/repo/."""
    clean_name = sanitize_filename(req.name.strip())
    if not clean_name or clean_name in (".", ".."):
        raise AppException(message="Nome de pasta inválido.", status_code=400)

    root, parent_dir, clean_parent = resolve_server_repo_target(req.parent_path, must_exist=True)
    if not parent_dir.is_dir():
        raise AppException(message="O caminho pai informado não é um diretório.", status_code=400)

    new_rel = f"{clean_parent}/{clean_name}" if clean_parent else clean_name
    _, target_dir, norm_rel = resolve_server_repo_target(new_rel, must_exist=False)
    if target_dir.exists():
        raise AppException(message=f"A pasta '{clean_name}' já existe neste diretório.", status_code=409)

    target_dir.mkdir(parents=True, exist_ok=False)
    st = target_dir.stat()
    display_root = get_server_repo_display_root()
    return StorageRepoFolderItem(
        name=clean_name,
        path=norm_rel,
        parent_path=clean_parent or None,
        host_path=f"{display_root}/{norm_rel}",
        subfolders_count=0,
        files_count=0,
        total_bytes=0,
        is_symlink=False,
        updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
    )


def upload_server_repo_file(
    workspace_id: uuid.UUID,
    folder_path: str,
    filename: str,
    data: bytes,
) -> StorageRepoFileItem:
    """Salva um arquivo enviado diretamente em /var/repo/{folder_path}/{filename}."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    clean_name = sanitize_filename(filename or "arquivo")
    _, parent_dir, clean_parent = resolve_server_repo_target(folder_path, must_exist=True)
    if not parent_dir.is_dir():
        raise AppException(message="O destino informado em /var/repo/ não é uma pasta.", status_code=400)

    rel_file = f"{clean_parent}/{clean_name}" if clean_parent else clean_name
    _, target_file, norm_rel = resolve_server_repo_target(rel_file, must_exist=False)
    target_file.write_bytes(data)
    return _build_repo_file_item(workspace_id, norm_rel, target_file)


def replace_server_repo_file_content(
    workspace_id: uuid.UUID,
    file_path: str,
    data: bytes,
    new_filename: str | None = None,
) -> StorageRepoFileItem:
    """Substitui o conteúdo binário de um arquivo físico em /var/repo/ (ex: após Crop/Rotação ou reenvio)."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    _, target_file, norm_rel = resolve_server_repo_target(file_path, must_exist=True)
    if not target_file.is_file():
        raise AppException(message="O caminho informado não é um arquivo.", status_code=400)

    target_file.write_bytes(data)
    if new_filename and new_filename.strip():
        clean_new = sanitize_filename(new_filename.strip())
        if clean_new and clean_new != target_file.name:
            parent_rel = "/".join(norm_rel.split("/")[:-1]) if "/" in norm_rel else ""
            renamed_rel = f"{parent_rel}/{clean_new}" if parent_rel else clean_new
            _, new_target, norm_renamed = resolve_server_repo_target(renamed_rel, must_exist=False)
            target_file.rename(new_target)
            target_file = new_target
            norm_rel = norm_renamed

    return _build_repo_file_item(workspace_id, norm_rel, target_file)


def rename_server_repo_item(
    req: StorageRepoRenameItemRequest,
) -> dict[str, str]:
    """Renomeia um arquivo ou pasta dentro de /var/repo/."""
    _, target_path, norm_rel = resolve_server_repo_target(req.path, must_exist=True)
    if not norm_rel:
        raise AppException(message="Não é permitido renomear a raiz /var/repo/.", status_code=400)

    clean_new = sanitize_filename(req.new_name.strip())
    if not clean_new or clean_new in (".", ".."):
        raise AppException(message="Novo nome inválido.", status_code=400)

    parent_rel = "/".join(norm_rel.split("/")[:-1]) if "/" in norm_rel else ""
    new_rel = f"{parent_rel}/{clean_new}" if parent_rel else clean_new
    _, new_target, norm_new_rel = resolve_server_repo_target(new_rel, must_exist=False)
    if new_target != target_path and new_target.exists():
        raise AppException(message=f"Já existe um item chamado '{clean_new}' neste diretório.", status_code=409)

    if new_target != target_path:
        target_path.rename(new_target)

    display_root = get_server_repo_display_root()
    return {
        "old_path": norm_rel,
        "new_path": norm_new_rel,
        "name": clean_new,
        "host_path": f"{display_root}/{norm_new_rel}",
    }


def delete_server_repo_item(
    path: str,
) -> dict[str, str]:
    """Remove um arquivo ou diretório de dentro do diretório raiz do repositório de servidor."""
    _, target_path, norm_rel = resolve_server_repo_target(path, must_exist=True)
    if not norm_rel:
        raise AppException(message="Operação negada: não é permitido excluir a raiz do repositório de servidor.", status_code=400)

    if target_path.is_symlink() or target_path.is_file():
        target_path.unlink()
    elif target_path.is_dir():
        shutil.rmtree(target_path)
    else:
        raise NotFoundException(message="Item não encontrado no repositório de servidor.")

    display_root = get_server_repo_display_root()
    return {"deleted_path": norm_rel, "host_path": f"{display_root}/{norm_rel}"}


def read_server_repo_text(
    path: str,
) -> StorageRepoTextResponse:
    """Lê o conteúdo UTF-8 de um arquivo de texto/código no repositório de servidor."""
    _, target_file, norm_rel = resolve_server_repo_target(path, must_exist=True)
    if not target_file.is_file():
        raise AppException(message="O caminho informado não é um arquivo.", status_code=400)

    raw_bytes = target_file.read_bytes()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1", errors="replace")

    st = target_file.stat()
    ct = guess_text_content_type(target_file.name)
    display_root = get_server_repo_display_root()
    return StorageRepoTextResponse(
        code=_format_repo_file_code(norm_rel),
        name=target_file.name,
        path=norm_rel,
        host_path=f"{display_root}/{norm_rel}",
        content_type=ct,
        file_size_bytes=len(raw_bytes),
        content=text,
        updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
    )


def save_server_repo_text(
    req: StorageRepoTextSaveRequest,
) -> StorageRepoTextResponse:
    """Cria ou atualiza um arquivo de texto/código no repositório de servidor."""
    _, target_path, norm_rel = resolve_server_repo_target(req.path, must_exist=False)
    if not norm_rel:
        raise AppException(message="Informe o caminho do arquivo no repositório de servidor.", status_code=400)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (req.content or "").encode("utf-8")
    target_path.write_bytes(encoded)

    if req.new_name and req.new_name.strip():
        clean_new = sanitize_filename(req.new_name.strip())
        if clean_new and clean_new != target_path.name:
            parent_rel = "/".join(norm_rel.split("/")[:-1]) if "/" in norm_rel else ""
            renamed_rel = f"{parent_rel}/{clean_new}" if parent_rel else clean_new
            _, new_target, norm_renamed = resolve_server_repo_target(renamed_rel, must_exist=False)
            target_path.rename(new_target)
            target_path = new_target
            norm_rel = norm_renamed

    st = target_path.stat()
    ct = guess_text_content_type(target_path.name)
    display_root = get_server_repo_display_root()
    return StorageRepoTextResponse(
        code=_format_repo_file_code(norm_rel),
        name=target_path.name,
        path=norm_rel,
        host_path=f"{display_root}/{norm_rel}",
        content_type=ct,
        file_size_bytes=len(encoded),
        content=req.content or "",
        updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
    )


def read_server_repo_spreadsheet(
    path: str,
    max_rows: int = 500,
) -> StorageSpreadsheetPreviewResponse:
    """Extrai abas e linhas de uma planilha (.xlsx, .xlsm, .ods, .xls) armazenada diretamente no repositório de servidor."""
    _, target_file, norm_rel = resolve_server_repo_target(path, must_exist=True)
    if not target_file.is_file():
        raise AppException(message="O caminho informado não é um arquivo.", status_code=400)

    raw_bytes = target_file.read_bytes()
    safe_limit = max(1, min(max_rows, 2000))
    ct = mimetypes.guess_type(target_file.name)[0] or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    sheets = parse_spreadsheet_bytes(
        data=raw_bytes,
        filename=target_file.name,
        max_rows=safe_limit,
    )
    st = target_file.stat()
    det_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"repo:{norm_rel}")
    display_root = get_server_repo_display_root()
    return StorageSpreadsheetPreviewResponse(
        file_id=det_uuid,
        code=_format_repo_file_code(norm_rel),
        filename=target_file.name,
        content_type=ct,
        file_size_bytes=len(raw_bytes),
        max_rows_per_sheet=safe_limit,
        sheets=sheets,
        host_file_path=f"{display_root}/{norm_rel}",
        updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
    )


def build_server_repo_zip_bytes(
    req: StorageRepoZipRequest,
) -> tuple[bytes, str]:
    """Empacota arquivos e pastas selecionados de /var/repo/ em um arquivo .ZIP em memória."""
    if not req.paths:
        raise AppException(message="Selecione ao menos um arquivo ou pasta para baixar em ZIP.", status_code=400)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_in in req.paths:
            _, target_path, norm_rel = resolve_server_repo_target(rel_in, must_exist=True)
            if target_path.is_file():
                zf.writestr(target_path.name, target_path.read_bytes())
            elif target_path.is_dir():
                base_parent = target_path.parent
                for dirpath, dirnames, filenames in os.walk(target_path):
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                    for fn in filenames:
                        if fn.startswith("."):
                            continue
                        fp = Path(dirpath) / fn
                        try:
                            if fp.is_file():
                                arcname = str(fp.relative_to(base_parent))
                                zf.writestr(arcname, fp.read_bytes())
                        except Exception:
                            continue

    archive_name = sanitize_filename(req.archive_name or "servidor-repo.zip")
    if not archive_name.lower().endswith(".zip"):
        archive_name = f"{archive_name}.zip"
    return buf.getvalue(), archive_name


