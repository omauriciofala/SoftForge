"""Ferramentas MCP (Model Context Protocol) da fatia Arquivos & Storage (FileBrowser Quantum)."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.storage.schemas import (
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
    read_text_file_content,
    update_text_file_content,
)
from src.slices.workspaces.models import WorkspaceMember

SLICE_MCP_META = {
    "slice_id": "storage",
    "slice_label": "Arquivos & Pastas (FileBrowser Quantum)",
    "category": "core",
    "description": "Navegação hierárquica de pastas e arquivos por escopo/ACL, leitura e criação de arquivos de texto/Markdown/JSON e geração de links de compartilhamento.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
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
                    "description": "Busca textual opcional por nome de arquivo ou pasta",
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
        "description": "Lê o conteúdo UTF-8 de um arquivo de texto, Markdown, JSON, YAML, CSV ou código armazenado no workspace.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "UUID do arquivo a ser lido",
                },
            },
            "required": ["file_id"],
        },
    },
    {
        "name": "write_storage_text_file",
        "description": "Cria um novo arquivo de texto/Markdown/JSON/código ou sobrescreve um existente se file_id for informado.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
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
            "required": ["filename", "content"],
        },
    },
    {
        "name": "create_storage_share_link",
        "description": "Gera um link público de compartilhamento para um arquivo ou pasta com expiração e senha opcionais.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "UUID do arquivo a compartilhar",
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
        fid = uuid.UUID(str(arguments["file_id"]))
        resp = await read_text_file_content(
            session=session,
            workspace_id=workspace_id,
            file_id=fid,
            user=user,
            membership=membership,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(resp.model_dump(mode="json"), indent=2)}
            ]
        }

    if tool_name == "write_storage_text_file":
        if arguments.get("file_id"):
            fid = uuid.UUID(str(arguments["file_id"]))
            upd_req = StorageTextFileUpdateRequest(
                content=str(arguments["content"]),
                filename=arguments.get("filename"),
            )
            saved = await update_text_file_content(
                session=session,
                workspace_id=workspace_id,
                file_id=fid,
                user=user,
                membership=membership,
                req=upd_req,
            )
        else:
            folder_id = (
                uuid.UUID(str(arguments["folder_id"])) if arguments.get("folder_id") else None
            )
            create_req = StorageTextFileCreateRequest(
                filename=str(arguments["filename"]),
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
        req = StorageShareLinkCreateRequest(
            file_id=uuid.UUID(str(arguments["file_id"])) if arguments.get("file_id") else None,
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
            req=req,
        )
        return {
            "content": [
                {"type": "text", "text": json.dumps(link.model_dump(mode="json"), indent=2)}
            ]
        }

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
