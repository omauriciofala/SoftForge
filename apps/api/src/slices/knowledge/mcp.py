"""Ferramentas MCP (Model Context Protocol) da fatia Conhecimento (Knowledge Base / pgvector RAG)."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.knowledge.models import KnowledgeChunk
from src.slices.knowledge.schemas import KnowledgeDocumentResponse
from src.slices.knowledge.service import (
    create_knowledge_document,
    delete_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
    semantic_search,
)

SLICE_MCP_META = {
    "slice_id": "knowledge",
    "slice_label": "Conhecimento (RAG / pgvector)",
    "category": "addon",
    "description": "Busca semântica vetorial (pgvector), listagem, leitura e ingestão de documentos na Base de Conhecimento.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_knowledge",
        "description": "Executa busca semântica vetorial (RAG / pgvector) na Base de Conhecimento do workspace.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta em linguagem natural ou termos técnicos para busca semântica",
                },
                "top_k": {
                    "type": "integer",
                    "default": 5,
                    "description": "Quantidade máxima de trechos (chunks) relevantes a retornar (1 a 20)",
                },
                "threshold": {
                    "type": "number",
                    "description": "Filtro opcional de similaridade mínima (0.0 a 1.0)",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_knowledge_documents",
        "description": "Lista os documentos indexados na Base de Conhecimento do workspace.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {
                    "type": "string",
                    "description": "Filtro opcional por título do documento",
                },
                "page": {
                    "type": "integer",
                    "default": 1,
                    "description": "Página da listagem",
                },
                "page_size": {
                    "type": "integer",
                    "default": 20,
                    "description": "Quantidade por página",
                },
            },
        },
    },
    {
        "name": "get_knowledge_document",
        "description": "Obtém um documento da Base de Conhecimento e seus trechos (chunks) indexados pelo UUID.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {
                    "type": "string",
                    "description": "UUID do documento na Base de Conhecimento",
                },
            },
            "required": ["document_id"],
        },
    },
    {
        "name": "ingest_knowledge_document",
        "description": "Ingere e indexa um novo documento em texto/markdown na Base de Conhecimento (divide em chunks e gera embeddings vetoriais).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Título do documento, manual, ADR ou procedimento",
                },
                "content": {
                    "type": "string",
                    "description": "Conteúdo completo do documento para indexação semântica",
                },
                "source_type": {
                    "type": "string",
                    "default": "mcp_agent",
                    "description": "Origem do documento (ex: 'mcp_agent', 'raw_text', 'markdown')",
                },
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "delete_knowledge_document",
        "description": "Remove um documento e todos os seus chunks vetoriais da Base de Conhecimento.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {
                    "type": "string",
                    "description": "UUID do documento a ser excluído",
                },
            },
            "required": ["document_id"],
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia knowledge."""
    if tool_name == "search_knowledge":
        query = str(arguments["query"]).strip()
        top_k = max(1, min(int(arguments.get("top_k", 5)), 20))
        threshold = float(arguments["threshold"]) if arguments.get("threshold") is not None else None
        results = await semantic_search(
            session=session,
            workspace_id=workspace_id,
            query=query,
            top_k=top_k,
            threshold=threshold,
        )
        serializable = [
            {
                "chunk_id": str(r["chunk_id"]),
                "document_id": str(r["document_id"]),
                "document_title": r["document_title"],
                "chunk_index": r["chunk_index"],
                "similarity": r["similarity"],
                "content": r["content"],
            }
            for r in results
        ]
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"query": query, "results": serializable, "total": len(serializable)}, indent=2),
                }
            ]
        }

    if tool_name == "list_knowledge_documents":
        items, total = await list_knowledge_documents(
            session=session,
            workspace_id=workspace_id,
            search=arguments.get("search"),
            page=int(arguments.get("page", 1)),
            page_size=int(arguments.get("page_size", 20)),
        )
        payload = [KnowledgeDocumentResponse.model_validate(d).model_dump(mode="json") for d in items]
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"documents": payload, "total": total}, indent=2),
                }
            ]
        }

    if tool_name == "get_knowledge_document":
        doc_id = uuid.UUID(str(arguments["document_id"]))
        doc = await get_knowledge_document(session, doc_id, workspace_id)
        if not doc:
            return {
                "content": [{"type": "text", "text": f"Documento {doc_id} não encontrado."}],
                "isError": True,
            }
        chunks_stmt = (
            select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == doc.id, KnowledgeChunk.workspace_id == workspace_id)
            .order_by(KnowledgeChunk.chunk_index.asc())
        )
        chunks_res = await session.execute(chunks_stmt)
        chunks = list(chunks_res.scalars().all())
        doc_dict = KnowledgeDocumentResponse.model_validate(doc).model_dump(mode="json")
        doc_dict["full_content"] = "\n\n".join(c.content for c in chunks)
        doc_dict["chunks"] = [
            {"chunk_index": c.chunk_index, "token_count": c.token_count, "content": c.content}
            for c in chunks
        ]
        return {"content": [{"type": "text", "text": json.dumps(doc_dict, indent=2)}]}

    if tool_name == "ingest_knowledge_document":
        user_id = getattr(user, "id", None) if user else None
        user_email = getattr(user, "email", None) if user else None
        doc = await create_knowledge_document(
            session=session,
            workspace_id=workspace_id,
            title=str(arguments["title"]).strip(),
            content=str(arguments["content"]),
            source_type=str(arguments.get("source_type") or "mcp_agent"),
            created_by_id=user_id,
            user_email=user_email,
        )
        doc_dict = KnowledgeDocumentResponse.model_validate(doc).model_dump(mode="json")
        return {"content": [{"type": "text", "text": json.dumps(doc_dict, indent=2)}]}

    if tool_name == "delete_knowledge_document":
        doc_id = uuid.UUID(str(arguments["document_id"]))
        user_id = getattr(user, "id", None) if user else None
        user_email = getattr(user, "email", None) if user else None
        deleted = await delete_knowledge_document(
            session=session,
            document_id=doc_id,
            workspace_id=workspace_id,
            user_id=user_id,
            user_email=user_email,
        )
        if not deleted:
            return {
                "content": [{"type": "text", "text": f"Documento {doc_id} não encontrado."}],
                "isError": True,
            }
        return {"content": [{"type": "text", "text": json.dumps({"deleted": True, "document_id": str(doc_id)}, indent=2)}]}

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
