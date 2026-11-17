"""Ferramentas MCP (Model Context Protocol) da fatia Arquivos & Storage (FileBrowser Quantum)."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.storage.schemas import (
    StorageFilePersonLinkInput,
    StorageFolderCreateRequest,
    StorageShareLinkCreateRequest,
    StorageTextFileCreateRequest,
    StorageTextFileUpdateRequest,
)
from src.slices.storage.service import (
    create_share_link,
    create_storage_folder,
    create_text_file,
    get_storage_explorer,
    get_workspace_file_by_code,
    is_spreadsheet_previewable_file,
    is_text_editable_file,
    map_file_to_response,
    read_spreadsheet_preview,
    read_text_file_content,
    set_workspace_file_persons,
    update_text_file_content,
)
from src.slices.workspaces.models import WorkspaceMember

SLICE_MCP_META = {
    "slice_id": "storage",
    "slice_label": "Arquivos & Pastas (FileBrowser Quantum)",
    "category": "core",
    "description": "Navegação hierárquica de pastas e arquivos por escopo/ACL, resolução direta por código curto (ARQ-XXXX), leitura e criação de arquivos de texto/Markdown/JSON e geração de links de compartilhamento.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_storage_file_by_code",
        "description": "Localiza um arquivo no Gerenciador de Arquivos pelo seu Código Curto (ex: ARQ-7F3A ou 7F3A), retornando metadados, caminho físico absoluto no servidor (/var/repo/...) e conteúdo textual caso seja texto/Markdown/JSON/código.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto do arquivo (ex: ARQ-7F3A ou 7F3A) ou UUID",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "list_storage_explorer",
        "description": "Navega nas pastas e arquivos do Gerenciador de Arquivos por escopo (shared, personal, module, trash).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "default": "shared",
                    "description": "Escopo: shared, personal, module ou trash",
                },
                "folder_id": {
                    "type": "string",
                    "description": "UUID opcional da pasta para listar seu conteúdo",
                },
                "search": {
                    "type": "string",
                    "description": "Busca textual opcional por código (ARQ-XXXX), nome de arquivo ou pasta",
                },
            },
        },
    },
    {
        "name": "create_storage_folder",
        "description": "Cria uma pasta ou subpasta no Gerenciador de Arquivos (escopo shared ou personal) com regras opcionais de ACL.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Nome da nova pasta",
                },
                "parent_id": {
                    "type": "string",
                    "description": "UUID opcional da pasta pai",
                },
                "scope": {
                    "type": "string",
                    "default": "shared",
                    "description": "Escopo: shared ou personal",
                },
                "description": {
                    "type": "string",
                    "description": "Descrição opcional da pasta",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "read_storage_text_file",
        "description": "Lê o conteúdo UTF-8 de um arquivo de texto, Markdown, JSON, YAML, CSV ou código armazenado no workspace (aceita file_id UUID ou código ARQ-XXXX).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto do arquivo (ex: ARQ-7F3A) ou UUID",
                },
                "file_id": {
                    "type": "string",
                    "description": "UUID ou código ARQ-XXXX do arquivo a ser lido",
                },
            },
        },
    },
    {
        "name": "read_storage_spreadsheet",
        "description": "Lê as abas (Sheets) e linhas tabulares de uma planilha (.xlsx, .xlsm, .ods, .xls) armazenada no workspace pelo código curto (ex: ARQ-7F3A) ou file_id.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto do arquivo de planilha (ex: ARQ-7F3A) ou UUID",
                },
                "file_id": {
                    "type": "string",
                    "description": "UUID ou código ARQ-XXXX da planilha a ser lida",
                },
                "max_rows": {
                    "type": "integer",
                    "default": 500,
                    "description": "Limite máximo de linhas retornadas por aba (padrão 500, máx 2000)",
                },
            },
        },
    },
    {
        "name": "write_storage_text_file",
        "description": "Cria um novo arquivo de texto/Markdown/JSON/código ou sobrescreve um existente se code (ARQ-XXXX) ou file_id for informado.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto opcional (ex: ARQ-7F3A) de arquivo existente para sobrescrever",
                },
                "file_id": {
                    "type": "string",
                    "description": "UUID opcional de um arquivo existente para sobrescrever",
                },
                "filename": {
                    "type": "string",
                    "description": "Nome do arquivo com extensão (ex: relatorio.md, dados.json)",
                },
                "content": {
                    "type": "string",
                    "description": "Conteúdo textual completo do arquivo",
                },
                "folder_id": {
                    "type": "string",
                    "description": "UUID opcional da pasta onde criar o arquivo",
                },
                "scope": {
                    "type": "string",
                    "default": "shared",
                    "description": "Escopo (shared ou personal)",
                },
            },
            "required": ["content"],
        },
    },
    {
        "name": "create_storage_share_link",
        "description": "Gera um link público de compartilhamento para um arquivo (por código ARQ-XXXX ou file_id) ou pasta com expiração e senha opcionais.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto do arquivo a compartilhar (ex: ARQ-7F3A)",
                },
                "file_id": {
                    "type": "string",
                    "description": "UUID ou código ARQ-XXXX do arquivo a compartilhar",
                },
                "folder_id": {
                    "type": "string",
                    "description": "UUID da pasta a compartilhar",
                },
                "title": {
                    "type": "string",
                    "description": "Título amigável do link",
                },
                "expires_in_hours": {
                    "type": "integer",
                    "description": "Validade do link em horas (ex: 24, 168)",
                },
                "max_downloads": {
                    "type": "integer",
                    "description": "Limite máximo de downloads",
                },
            },
        },
    },
    {
        "name": "link_storage_file_persons",
        "description": "Vincula uma ou mais Pessoas (do módulo Pessoas) a um documento/arquivo pelo código ARQ-XXXX ou file_id, permitindo informar opcionalmente o papel no documento (role_label) e data de validade (expires_at YYYY-MM-DD).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Código curto do arquivo (ex: ARQ-7F3A) ou UUID",
                },
                "links": {
                    "type": "array",
                    "description": "Lista de Pessoas a vincular ao arquivo",
                    "items": {
                        "type": "object",
                        "properties": {
                            "person_id": {"type": "string", "description": "UUID da Pessoa"},
                            "role_label": {"type": "string", "description": "Papel opcional (ex: Titular, Contratante, Contratada)"},
                            "expires_at": {"type": "string", "description": "Data de validade opcional (YYYY-MM-DD)"},
                            "notes": {"type": "string", "description": "Observação opcional"},
                        },
                        "required": ["person_id"],
                    },
                },
            },
            "required": ["code", "links"],
        },
    },
]


async def _get_membership(
    session: AsyncSession, workspace_id: uuid.UUID, user: Any
) -> WorkspaceMember | None:
    if not user or not getattr(user, "id", None):
        return None
    res = await session.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    return res.scalar_one_or_none()


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia storage."""
    membership = await _get_membership(session, workspace_id, user)

    if tool_name == "get_storage_file_by_code":
        raw_code = str(arguments.get("code") or arguments.get("file_id") or "")
        stored = await get_workspace_file_by_code(
            session=session,
            workspace_id=workspace_id,
            code_or_id=raw_code,
        )
        dto = map_file_to_response(stored).model_dump(mode="json")
        if is_text_editable_file(stored.filename, stored.content_type):
            try:
                text_resp = await read_text_file_content(
                    session=session,
                    workspace_id=workspace_id,
                    file_id=stored.id,
                    user=user,
                    membership=membership,
                )
                dto["text_content"] = text_resp.content
            except Exception:
                dto["text_content"] = None
        elif is_spreadsheet_previewable_file(stored.filename, stored.content_type):
            try:
                sheet_resp = await read_spreadsheet_preview(
                    session=session,
                    workspace_id=workspace_id,
                    file_id=stored.id,
                    user=user,
                    membership=membership,
                    max_rows=500,
                )
                dto["spreadsheet_preview"] = sheet_resp.model_dump(mode="json")["sheets"]
            except Exception:
                dto["spreadsheet_preview"] = None
        return {
            "content": [
                {"type": "text", "text": json.dumps(dto, indent=2)}
            ]
        }

    if tool_name == "list_storage_explorer":
        fid = uuid.UUID(str(arguments["folder_id"])) if arguments.get("folder_id") else None
        resp = await get_storage_explorer(
            session=session,
            workspace_id=workspace_id,
            user=user,
            membership=membership,
            scope=str(arguments.get("scope") or "shared"),
            folder_id=fid,
            search=arguments.get("search"),
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(resp.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "create_storage_folder":
        pid = uuid.UUID(str(arguments["parent_id"])) if arguments.get("parent_id") else None
        req = StorageFolderCreateRequest(
            name=str(arguments["name"]),
            parent_id=pid,
            scope=str(arguments.get("scope") or "shared"),
            description=arguments.get("description"),
        )
        folder = await create_storage_folder(
            session=session,
            workspace_id=workspace_id,
            user=user,
            membership=membership,
            req=req,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(folder.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "read_storage_text_file":
        raw_ref = str(arguments.get("code") or arguments.get("file_id") or "")
        stored = await get_workspace_file_by_code(
            session=session,
            workspace_id=workspace_id,
            code_or_id=raw_ref,
        )
        text_resp = await read_text_file_content(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            user=user,
            membership=membership,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(text_resp.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "read_storage_spreadsheet":
        raw_ref = str(arguments.get("code") or arguments.get("file_id") or "")
        max_rows = int(arguments.get("max_rows") or 500)
        stored = await get_workspace_file_by_code(
            session=session,
            workspace_id=workspace_id,
            code_or_id=raw_ref,
        )
        sheet_resp = await read_spreadsheet_preview(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            user=user,
            membership=membership,
            max_rows=max_rows,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(sheet_resp.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "write_storage_text_file":
        raw_ref = str(arguments.get("code") or arguments.get("file_id") or "").strip()
        if raw_ref:
            stored = await get_workspace_file_by_code(
                session=session,
                workspace_id=workspace_id,
                code_or_id=raw_ref,
            )
            upd_req = StorageTextFileUpdateRequest(
                content=str(arguments["content"]),
                filename=arguments.get("filename"),
            )
            saved = await update_text_file_content(
                session=session,
                workspace_id=workspace_id,
                file_id=stored.id,
                user=user,
                membership=membership,
                req=upd_req,
            )
        else:
            folder_id = (
                uuid.UUID(str(arguments["folder_id"])) if arguments.get("folder_id") else None
            )
            create_req = StorageTextFileCreateRequest(
                filename=str(arguments.get("filename") or "nota.md"),
                content=str(arguments["content"]),
                folder_id=folder_id,
                scope=str(arguments.get("scope") or "shared"),
            )
            saved = await create_text_file(
                session=session,
                workspace_id=workspace_id,
                user=user,
                membership=membership,
                req=create_req,
            )
        return {
            "content": [
                {"type": "text", "text": json.dumps(saved.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "create_storage_share_link":
        resolved_file_id: uuid.UUID | None = None
        raw_ref = str(arguments.get("code") or arguments.get("file_id") or "").strip()
        if raw_ref:
            stored = await get_workspace_file_by_code(
                session=session,
                workspace_id=workspace_id,
                code_or_id=raw_ref,
            )
            resolved_file_id = stored.id

        share_req = StorageShareLinkCreateRequest(
            file_id=resolved_file_id,
            folder_id=uuid.UUID(str(arguments["folder_id"])) if arguments.get("folder_id") else None,
            title=arguments.get("title"),
            expires_in_hours=int(arguments["expires_in_hours"])
            if arguments.get("expires_in_hours")
            else None,
            max_downloads=int(arguments["max_downloads"])
            if arguments.get("max_downloads")
            else None,
        )
        link = await create_share_link(
            session=session,
            workspace_id=workspace_id,
            user=user,
            req=share_req,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(link.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "link_storage_file_persons":
        raw_ref = str(arguments.get("code") or arguments.get("file_id") or "").strip()
        stored = await get_workspace_file_by_code(
            session=session,
            workspace_id=workspace_id,
            code_or_id=raw_ref,
        )
        raw_links = arguments.get("links") or []
        parsed_links: list[StorageFilePersonLinkInput] = []
        for item in raw_links:
            if isinstance(item, dict) and item.get("person_id"):
                parsed_links.append(StorageFilePersonLinkInput(**item))
        updated = await set_workspace_file_persons(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            links=parsed_links,
            user=user,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(map_file_to_response(updated).model_dump(mode="json"), indent=2)}
            ]
        }

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
