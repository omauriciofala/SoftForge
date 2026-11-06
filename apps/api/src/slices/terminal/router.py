import uuid
from typing import Annotated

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
    TerminalCatalogResponse,
    TerminalResizeRequest,
    TerminalSessionCreateRequest,
    TerminalSessionListResponse,
    TerminalSessionResponse,
)
from src.slices.terminal.service import (
    close_terminal_session,
    create_terminal_session,
    get_terminal_catalog,
    list_terminal_sessions,
    resize_terminal_session,
    stream_terminal_websocket,
)
from src.slices.workspaces.dependencies import require_workspace_role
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
) -> TerminalCatalogResponse:
    _ = workspace_id
    return await get_terminal_catalog()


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
) -> TerminalSessionListResponse:
    items = await list_terminal_sessions(workspace_id)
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
) -> TerminalSessionResponse:
    return await create_terminal_session(
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        req=req,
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
) -> TerminalSessionResponse:
    return await resize_terminal_session(
        workspace_id=workspace_id,
        session_id=session_id,
        cols=req.cols,
        rows=req.rows,
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Encerrar sessão de terminal PTY",
    description="Envia SIGHUP/SIGTERM ao processo no PTY e remove a sessão. Requer Admin.",
)
async def delete_session(
    workspace_id: uuid.UUID,
    session_id: str,
    _current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> Response:
    await close_terminal_session(workspace_id=workspace_id, session_id=session_id)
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
    if not member:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await stream_terminal_websocket(
        websocket=websocket,
        workspace_id=workspace_id,
        session_id=session_id,
        cols=cols,
        rows=rows,
    )
