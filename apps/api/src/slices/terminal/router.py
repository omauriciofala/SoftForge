import uuid
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Response,
    WebSocket,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import decode_token
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.terminal.schemas import (
    TerminalAgentSettingsResponse,
    TerminalAgentSettingsUpdateRequest,
    TerminalCatalogResponse,
    TerminalResizeRequest,
    TerminalSessionCreateRequest,
    TerminalSessionInputRequest,
    TerminalSessionListResponse,
    TerminalSessionResponse,
    TerminalSnippetCreateRequest,
    TerminalSnippetItem,
    TerminalSnippetListResponse,
    TerminalSnippetUpdateRequest,
)
from src.slices.terminal.service import (
    close_terminal_session,
    create_terminal_session,
    create_terminal_snippet,
    delete_terminal_snippet,
    get_terminal_agent_settings,
    get_terminal_catalog,
    list_terminal_sessions,
    list_terminal_snippets,
    promote_terminal_session,
    resize_terminal_session,
    send_terminal_session_input,
    stream_terminal_websocket,
    update_terminal_agent_settings,
    update_terminal_snippet,
)
from src.slices.workspaces.dependencies import (
    member_can_use_module,
    require_workspace_role,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/terminal",
    tags=["Terminal PTY & Governança Técnica"],
)


@router.get(
    "/catalog",
    response_model=TerminalCatalogResponse,
    summary="Obter catálogo de perfis e diretórios do Terminal PTY",
    description="Retorna os perfis disponíveis (Hermes TUI, Antigravity CLI, Bash Host e Container Shell) e diretórios de trabalho permitidos. Requer Admin.",
)
async def get_catalog(
    workspace_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalCatalogResponse:
    return await get_terminal_catalog(db=session, workspace_id=workspace_id)


@router.get(
    "/sessions",
    response_model=TerminalSessionListResponse,
    summary="Listar sessões de terminal PTY ativas no Workspace",
    description="Lista todas as abas/sessões PTY em execução ou recém-encerradas do workspace. Requer Admin.",
)
async def list_sessions(
    workspace_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalSessionListResponse:
    items = await list_terminal_sessions(workspace_id, db=session)
    return TerminalSessionListResponse(items=items)


@router.post(
    "/sessions",
    response_model=TerminalSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar nova sessão de terminal PTY",
    description="Cria um novo pseudo-terminal POSIX persistente com RingBuffer de 1 MiB. Requer Admin.",
)
async def create_session(
    workspace_id: uuid.UUID,
    req: TerminalSessionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalSessionResponse:
    return await create_terminal_session(
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        req=req,
        db=session,
    )


@router.post(
    "/sessions/{session_id}/resize",
    response_model=TerminalSessionResponse,
    summary="Redimensionar janela do PTY (colunas x linhas)",
    description="Aplica TIOCSWINSZ e envia SIGWINCH ao grupo de processos do PTY. Requer Admin.",
)
async def resize_session(
    workspace_id: uuid.UUID,
    session_id: str,
    req: TerminalResizeRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalSessionResponse:
    return await resize_terminal_session(
        workspace_id=workspace_id,
        session_id=session_id,
        cols=req.cols,
        rows=req.rows,
        db=session,
    )


@router.post(
    "/sessions/{session_id}/input",
    response_model=TerminalSessionResponse,
    summary="Injetar comando ou texto no stdin da sessão PTY",
    description="Envia texto ou comando diretamente para a sessão PTY ativa (com ou sem Enter no final). Requer Admin.",
)
async def send_session_input(
    workspace_id: uuid.UUID,
    session_id: str,
    req: TerminalSessionInputRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalSessionResponse:
    return await send_terminal_session_input(
        workspace_id=workspace_id,
        session_id=session_id,
        data=req.data,
        append_newline=req.append_newline,
        db=session,
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Encerrar sessão de terminal PTY",
    description="Envia SIGHUP/SIGTERM ao processo no PTY e remove a sessão. Permite optar por manter pendente ou cancelar tarefa aberta vinculada. Requer Admin.",
)
async def delete_session(
    workspace_id: uuid.UUID,
    session_id: str,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    unfinished_task_action: Literal["keep_pending", "cancel"] | None = Query(
        default=None,
        description="Ação opcional quando a aba possui tarefa salva ainda em aberto: keep_pending ou cancel",
    ),
) -> Response:
    await close_terminal_session(
        workspace_id=workspace_id,
        session_id=session_id,
        unfinished_task_action=unfinished_task_action,
        db=session,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sessions/{session_id}/promote",
    response_model=TerminalSessionResponse,
    summary="Promover sessão efêmera do drawer global para o Console /ia/<agente>",
)
async def promote_session(
    workspace_id: uuid.UUID,
    session_id: str,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalSessionResponse:
    return await promote_terminal_session(
        workspace_id=workspace_id,
        session_id=session_id,
        db=session,
    )


@router.get(
    "/agent-settings",
    response_model=TerminalAgentSettingsResponse,
    summary="Listar visibilidade por workspace dos agentes do drawer Terminal de Agentes",
)
async def get_agent_settings(
    workspace_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalAgentSettingsResponse:
    return await get_terminal_agent_settings(session, workspace_id)


@router.put(
    "/agent-settings",
    response_model=TerminalAgentSettingsResponse,
    summary="Atualizar habilitação dos agentes no drawer Terminal de Agentes (mínimo 1)",
)
async def put_agent_settings(
    workspace_id: uuid.UUID,
    req: TerminalAgentSettingsUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TerminalAgentSettingsResponse:
    return await update_terminal_agent_settings(
        session, workspace_id, current_user.id, req
    )


@router.get(
    "/snippets",
    response_model=TerminalSnippetListResponse,
    summary="Listar Comandos Rápidos e Snippets do Terminal",
    description="Retorna a biblioteca operacional pré-carregada do SoftForge consolidada com os snippets customizados do workspace. Requer Admin.",
)
async def get_snippets(
    workspace_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> TerminalSnippetListResponse:
    items = await list_terminal_snippets(workspace_id)
    return TerminalSnippetListResponse(items=items)


@router.post(
    "/snippets",
    response_model=TerminalSnippetItem,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo Snippet de Comando Rápido no Workspace",
    description="Salva um comando rápido reutilizável no catálogo do Terminal do workspace. Requer Admin.",
)
async def post_snippet(
    workspace_id: uuid.UUID,
    req: TerminalSnippetCreateRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> TerminalSnippetItem:
    return await create_terminal_snippet(workspace_id=workspace_id, req=req)


@router.put(
    "/snippets/{snippet_id}",
    response_model=TerminalSnippetItem,
    summary="Atualizar Snippet de Comando Rápido customizado",
    description="Atualiza título, comando, categoria, diretório ou modo de execução de um snippet customizado. Requer Admin.",
)
async def put_snippet(
    workspace_id: uuid.UUID,
    snippet_id: str,
    req: TerminalSnippetUpdateRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> TerminalSnippetItem:
    return await update_terminal_snippet(
        workspace_id=workspace_id,
        snippet_id=snippet_id,
        req=req,
    )


@router.delete(
    "/snippets/{snippet_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover Snippet de Comando Rápido customizado",
    description="Remove um snippet customizado do workspace (snippets nativos não podem ser excluídos). Requer Admin.",
)
async def remove_snippet(
    workspace_id: uuid.UUID,
    snippet_id: str,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> Response:
    await delete_terminal_snippet(workspace_id=workspace_id, snippet_id=snippet_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.websocket("/sessions/{session_id}/ws")
async def terminal_websocket_endpoint(
    websocket: WebSocket,
    workspace_id: uuid.UUID,
    session_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    token: str | None = Query(default=None, description="JWT Access Token do operador autenticado"),
    cols: int | None = Query(default=None, ge=20, le=500),
    rows: int | None = Query(default=None, ge=5, le=200),
) -> None:
    """Canal WebSocket Full-Duplex para terminal PTY interativo (@xterm/xterm)."""
    raw_token = token or websocket.cookies.get("access_token")
    if not raw_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    try:
        payload = decode_token(raw_token)
        user_id_str = payload.get("sub")
        if not user_id_str:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user_id = uuid.UUID(user_id_str)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == user_id,
        WorkspaceMember.role.in_([WorkspaceRole.OWNER, WorkspaceRole.ADMIN]),
    )
    result = await session.execute(stmt)
    member = result.scalar_one_or_none()
    if not member or not member_can_use_module(member, "terminal"):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await stream_terminal_websocket(
        websocket=websocket,
        workspace_id=workspace_id,
        session_id=session_id,
        cols=cols,
        rows=rows,
        db=session,
    )
