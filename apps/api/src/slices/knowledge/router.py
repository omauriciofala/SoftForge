import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.knowledge.schemas import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
    SemanticSearchResultItem,
)
from src.slices.knowledge.service import (
    create_knowledge_document,
    delete_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
    semantic_search,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge", tags=["Base de Conhecimento & RAG (pgvector)"])


@router.post(
    "/documents",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingerir documento na Base de Conhecimento",
    description="Fatia o texto em chunks, gera embeddings e indexa no pgvector. Requer perfil de Administrador.",
)
async def create_document(
    workspace_id: uuid.UUID,
    req: KnowledgeDocumentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> KnowledgeDocumentResponse:
    doc = await create_knowledge_document(
        session=session,
        workspace_id=workspace_id,
        title=req.title,
        content=req.content,
        source_type=req.source_type,
        file_id=req.file_id,
        created_by_id=current_user.id,
        user_email=current_user.email,
    )
    return KnowledgeDocumentResponse.model_validate(doc)


@router.get(
    "/documents",
    response_model=KnowledgeDocumentListResponse,
    summary="Listar documentos da Base de Conhecimento",
    description="Retorna os documentos indexados no Workspace com métricas de chunks. Requer membro do Workspace.",
)
async def list_documents(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = Query(None, description="Filtro opcional por título"),
    page: int = Query(1, ge=1, description="Número da página"),
    page_size: int = Query(20, ge=1, le=100, description="Tamanho da página"),
) -> KnowledgeDocumentListResponse:
    items, total = await list_knowledge_documents(
        session=session,
        workspace_id=workspace_id,
        search=search,
        page=page,
        page_size=page_size,
    )
    return KnowledgeDocumentListResponse(
        items=[KnowledgeDocumentResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/documents/{document_id}",
    response_model=KnowledgeDocumentResponse,
    summary="Obter detalhes de um documento indexado",
    description="Retorna o documento e suas estatísticas de segmentação.",
)
async def get_document(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> KnowledgeDocumentResponse:
    doc = await get_knowledge_document(session=session, document_id=document_id, workspace_id=workspace_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento não encontrado neste workspace.")
    return KnowledgeDocumentResponse.model_validate(doc)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir documento e seus chunks vetoriais",
    description="Remove o documento e descarrega todos os vetores indexados no pgvector. Requer Administrador.",
)
async def delete_document(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    success = await delete_knowledge_document(
        session=session,
        document_id=document_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento não encontrado.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/search",
    response_model=SemanticSearchResponse,
    summary="Busca Semântica por Similaridade (pgvector)",
    description="Compara o embedding da pergunta com os chunks indexados no Workspace e retorna os trechos mais próximos.",
)
async def search_knowledge(
    workspace_id: uuid.UUID,
    req: SemanticSearchRequest,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SemanticSearchResponse:
    results = await semantic_search(
        session=session,
        workspace_id=workspace_id,
        query=req.query,
        top_k=req.top_k,
        threshold=req.threshold,
    )
    return SemanticSearchResponse(
        query=req.query,
        results=[SemanticSearchResultItem(**res) for res in results],
        total_found=len(results),
    )
