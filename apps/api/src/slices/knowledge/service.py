import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import logger
from src.slices.audit.service import log_audit_event
from src.slices.knowledge.embeddings import (
    calculate_cosine_similarity,
    chunk_text,
    generate_embedding,
)
from src.slices.knowledge.models import KnowledgeChunk, KnowledgeDocument


async def create_knowledge_document(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    title: str,
    content: str,
    source_type: str = "raw_text",
    file_id: uuid.UUID | None = None,
    created_by_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> KnowledgeDocument:
    """Ingere um documento, divide em chunks semânticos, gera embeddings e persiste no banco."""
    chunks = chunk_text(content)
    if not chunks:
        chunks = [content.strip() or "Documento vazio"]

    doc = KnowledgeDocument(
        workspace_id=workspace_id,
        title=title,
        source_type=source_type,
        file_id=file_id,
        status="indexed",
        chunks_count=len(chunks),
        char_count=len(content),
        created_by_id=created_by_id,
    )
    session.add(doc)
    await session.flush()

    for idx, chunk_str in enumerate(chunks):
        embedding_vec = generate_embedding(chunk_str)
        chunk = KnowledgeChunk(
            workspace_id=workspace_id,
            document_id=doc.id,
            chunk_index=idx,
            content=chunk_str,
            embedding=embedding_vec,
            token_count=len(chunk_str.split()),
            metadata_json={"source": title, "index": idx},
        )
        session.add(chunk)

    await session.commit()
    await session.refresh(doc)

    logger.info(
        f"[Knowledge] Documento '{title}' ({doc.id}) indexado com {len(chunks)} chunks "
        f"no workspace {workspace_id}"
    )

    await log_audit_event(
        action="knowledge.document.created",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        workspace_id=workspace_id,
        user_id=created_by_id,
        user_email=user_email,
    )

    return doc


async def list_knowledge_documents(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KnowledgeDocument], int]:
    """Lista documentos indexados na base de conhecimento com paginação."""
    base_query = select(KnowledgeDocument).where(KnowledgeDocument.workspace_id == workspace_id)

    if search:
        base_query = base_query.where(KnowledgeDocument.title.ilike(f"%{search}%"))

    count_query = select(func.count()).select_from(base_query.subquery())
    total_res = await session.execute(count_query)
    total = total_res.scalar_one()

    query = (
        base_query.order_by(KnowledgeDocument.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    res = await session.execute(query)
    items = list(res.scalars().all())

    return items, total


async def get_knowledge_document(
    session: AsyncSession,
    document_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> KnowledgeDocument | None:
    """Busca um documento específico pelo ID dentro do Workspace."""
    query = select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.workspace_id == workspace_id,
    )
    result = await session.execute(query)
    return result.scalar_one_or_none()


async def delete_knowledge_document(
    session: AsyncSession,
    document_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> bool:
    """Remove um documento e todos os seus chunks associados."""
    doc = await get_knowledge_document(session, document_id, workspace_id)
    if not doc:
        return False

    await session.delete(doc)
    await session.commit()

    logger.info(f"[Knowledge] Documento '{doc.title}' ({document_id}) removido do workspace {workspace_id}")

    await log_audit_event(
        action="knowledge.document.deleted",
        resource_type="knowledge_document",
        resource_id=str(document_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )

    return True


async def semantic_search(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    query: str,
    top_k: int = 5,
    threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Executa busca semântica por similaridade de embeddings utilizando pgvector ou fallback SQLite."""
    query_vector = generate_embedding(query)

    bind = session.bind or session.get_bind()
    is_sqlite = bind and bind.dialect.name == "sqlite"

    if not is_sqlite:
        # PostgreSQL nativo com extensão pgvector e operador <=>
        distance_col = KnowledgeChunk.embedding.cosine_distance(query_vector).label("distance")
        stmt = (
            select(
                KnowledgeChunk.id.label("chunk_id"),
                KnowledgeChunk.document_id,
                KnowledgeDocument.title.label("document_title"),
                KnowledgeChunk.content,
                KnowledgeChunk.chunk_index,
                distance_col,
            )
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .where(KnowledgeChunk.workspace_id == workspace_id)
            .order_by(distance_col)
            .limit(top_k * 2)
        )
        results = await session.execute(stmt)

        output: list[dict[str, Any]] = []
        for row in results.all():
            dist = float(row.distance) if row.distance is not None else 1.0
            similarity = round(max(0.0, 1.0 - (dist / 2.0)), 4)
            if threshold is not None and similarity < threshold:
                continue
            output.append(
                {
                    "chunk_id": row.chunk_id,
                    "document_id": row.document_id,
                    "document_title": row.document_title,
                    "content": row.content,
                    "chunk_index": row.chunk_index,
                    "similarity": similarity,
                }
            )
            if len(output) >= top_k:
                break
        return output

    # Fallback para ambiente de testes em memória (SQLite)
    fallback_stmt = (
        select(KnowledgeChunk, KnowledgeDocument.title.label("document_title"))
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeChunk.workspace_id == workspace_id)
    )
    fallback_results = await session.execute(fallback_stmt)

    scored: list[dict[str, Any]] = []
    for chunk, doc_title in fallback_results.all():
        if chunk.embedding is not None:
            sim = calculate_cosine_similarity(query_vector, chunk.embedding)
            if threshold is not None and sim < threshold:
                continue
            scored.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": chunk.document_id,
                    "document_title": doc_title,
                    "content": chunk.content,
                    "chunk_index": chunk.chunk_index,
                    "similarity": sim,
                }
            )

    scored.sort(key=lambda x: x["similarity"], reverse=True)
    return scored[:top_k]
