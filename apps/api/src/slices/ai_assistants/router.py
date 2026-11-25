import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.ai_assistants.schemas import (
    AiAssistantCreate,
    AiAssistantResponse,
    AiAssistantUpdate,
    AiPromptRenderRequest,
    AiPromptRenderResponse,
    AiPromptTemplateCreate,
    AiPromptTemplateResponse,
    AiPromptTemplateUpdate,
)
from src.slices.ai_assistants.service import (
    create_assistant,
    create_prompt_template,
    delete_assistant,
    delete_prompt_template,
    get_assistant_or_404,
    get_prompt_template_or_404,
    list_assistants,
    list_prompt_templates,
    render_saved_prompt_template,
    update_assistant,
    update_prompt_template,
)
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Assistentes & Prompts IA"])


@router.get(
    "/workspaces/{workspace_id}/ai-prompts",
    response_model=list[AiPromptTemplateResponse],
    summary="Listar templates da Biblioteca de Prompts do Workspace",
)
async def list_prompts_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    category: str | None = Query(default=None),
    active_only: bool = Query(default=False),
) -> list[AiPromptTemplateResponse]:
    items = await list_prompt_templates(
        session,
        workspace_id,
        category=category,
        active_only=active_only,
    )
    return [AiPromptTemplateResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/ai-prompts",
    response_model=AiPromptTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar template de Prompt com variáveis {{var}}",
)
async def create_prompt_endpoint(
    workspace_id: uuid.UUID,
    req: AiPromptTemplateCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiPromptTemplateResponse:
    tpl = await create_prompt_template(session, workspace_id, req, user_id=current_user.id)
    return AiPromptTemplateResponse.model_validate(tpl)


@router.get(
    "/workspaces/{workspace_id}/ai-prompts/{template_id}",
    response_model=AiPromptTemplateResponse,
    summary="Obter detalhes de um template de Prompt",
)
async def get_prompt_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiPromptTemplateResponse:
    tpl = await get_prompt_template_or_404(session, workspace_id, template_id)
    return AiPromptTemplateResponse.model_validate(tpl)


@router.patch(
    "/workspaces/{workspace_id}/ai-prompts/{template_id}",
    response_model=AiPromptTemplateResponse,
    summary="Atualizar template de Prompt",
)
async def update_prompt_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: AiPromptTemplateUpdate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiPromptTemplateResponse:
    tpl = await update_prompt_template(session, workspace_id, template_id, req)
    return AiPromptTemplateResponse.model_validate(tpl)


@router.delete(
    "/workspaces/{workspace_id}/ai-prompts/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir template de Prompt",
)
async def delete_prompt_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_prompt_template(session, workspace_id, template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/workspaces/{workspace_id}/ai-prompts/{template_id}/render",
    response_model=AiPromptRenderResponse,
    summary="Renderizar template de Prompt preenchendo variáveis {{var}}",
)
async def render_prompt_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: AiPromptRenderRequest,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiPromptRenderResponse:
    return await render_saved_prompt_template(session, workspace_id, template_id, req.variables)


@router.get(
    "/workspaces/{workspace_id}/ai-assistants",
    response_model=list[AiAssistantResponse],
    summary="Listar Assistentes de IA configurados no Workspace",
)
async def list_assistants_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    active_only: bool = Query(default=False),
    scope: str | None = Query(default=None),
) -> list[AiAssistantResponse]:
    items = await list_assistants(session, workspace_id, active_only=active_only, scope=scope)
    return [AiAssistantResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/ai-assistants",
    response_model=AiAssistantResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar Assistente de IA no Agêntico",
)
async def create_assistant_endpoint(
    workspace_id: uuid.UUID,
    req: AiAssistantCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiAssistantResponse:
    item = await create_assistant(session, workspace_id, req, user_id=current_user.id)
    return AiAssistantResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/ai-assistants/{assistant_id}",
    response_model=AiAssistantResponse,
    summary="Obter detalhes de um Assistente de IA",
)
async def get_assistant_endpoint(
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiAssistantResponse:
    item = await get_assistant_or_404(session, workspace_id, assistant_id)
    return AiAssistantResponse.model_validate(item)


@router.patch(
    "/workspaces/{workspace_id}/ai-assistants/{assistant_id}",
    response_model=AiAssistantResponse,
    summary="Atualizar Assistente de IA",
)
async def update_assistant_endpoint(
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
    req: AiAssistantUpdate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiAssistantResponse:
    item = await update_assistant(session, workspace_id, assistant_id, req)
    return AiAssistantResponse.model_validate(item)


@router.delete(
    "/workspaces/{workspace_id}/ai-assistants/{assistant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir Assistente de IA",
)
async def delete_assistant_endpoint(
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_assistant(session, workspace_id, assistant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
