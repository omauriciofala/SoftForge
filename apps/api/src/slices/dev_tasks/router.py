import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.core.errors import AppException
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.dev_tasks.interview import (
    answer_open_question,
    compile_dev_task_interview,
    draft_plan_from_compilation,
    self_evaluate_dev_task,
)
from src.slices.dev_tasks.models import DevTaskStatus, normalize_dev_task_status
from src.slices.dev_tasks.remote_execution import cancel_remote_execution
from src.slices.dev_tasks.schemas import (
    DevTaskAnswerQuestionRequest,
    DevTaskAnswerQuestionResponse,
    DevTaskApprove,
    DevTaskAutoDispatchSettingsResponse,
    DevTaskAutoDispatchSettingsUpdate,
    DevTaskClaim,
    DevTaskCompileInterviewRequest,
    DevTaskCompileInterviewResponse,
    DevTaskComplete,
    DevTaskConfirmNew,
    DevTaskConsolidate,
    DevTaskCreate,
    DevTaskDraftPlanRequest,
    DevTaskDraftPlanResponse,
    DevTaskExecuteRequest,
    DevTaskExecuteResponse,
    DevTaskFail,
    DevTaskInterviewTerminalRequest,
    DevTaskInterviewTerminalResponse,
    DevTaskListResponse,
    DevTaskNoteCreate,
    DevTaskNoteResponse,
    DevTaskPlan,
    DevTaskPromoteRelease,
    DevTaskPromoteReleaseResponse,
    DevTaskReopenInterview,
    DevTaskResponse,
    DevTaskResumeConversationRequest,
    DevTaskResumeConversationResponse,
    DevTaskReturn,
    DevTaskSelfEvaluateRequest,
    DevTaskSelfEvaluationResponse,
    DevTaskStageCountsResponse,
    DevTaskSubmit,
    DevTaskUpdate,
    DevTaskWhatsAppAvailableGroupItem,
    DevTaskWhatsAppGroupCreate,
    DevTaskWhatsAppGroupResponse,
    DevTaskWhatsAppGroupUpdate,
    DevTaskWhatsAppTestSendRequest,
    DevTaskWhatsAppTestSendResponse,
)
from src.slices.dev_tasks.service import (
    add_dev_task_note,
    approve_dev_task,
    claim_dev_task,
    complete_dev_task,
    confirm_new_dev_task,
    consolidate_dev_tasks,
    create_dev_task,
    delete_dev_task,
    escalate_dev_task,
    execute_dev_task,
    fail_dev_task,
    get_auto_dispatch_settings,
    get_dev_task_stage_counts,
    list_dev_tasks,
    plan_dev_task,
    promote_release_tasks,
    reopen_interview_dev_task,
    resolve_dev_task_by_ref,
    resolve_project_ref_for_dev_task,
    resume_dev_task_conversation,
    return_dev_task,
    start_interview_dev_task,
    start_interview_terminal_session,
    submit_dev_task,
    update_auto_dispatch_settings,
    update_dev_task,
)
from src.slices.dev_tasks.solicitations_router import solicitations_router
from src.slices.dev_tasks.solicitations_schemas import DevTaskEscalateRequest
from src.slices.dev_tasks.whatsapp_channel import (
    create_whatsapp_group,
    delete_whatsapp_group,
    list_available_whatsapp_groups,
    list_whatsapp_groups,
    send_test_whatsapp_group_message,
    update_whatsapp_group,
)
from src.slices.webhooks.service import trigger_webhook_event
from src.slices.workspaces.dependencies import (
    member_can_use_module,
    module_access_restricted,
    require_workspace_role,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(prefix="/workspaces/{workspace_id}/dev-tasks", tags=["Tarefas de Desenvolvimento (DevTasks)"])


@router.post("", response_model=DevTaskResponse, status_code=status.HTTP_201_CREATED)
async def create(
    workspace_id: uuid.UUID,
    req: DevTaskCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskResponse:
    _ = membership
    task = await create_dev_task(session, workspace_id, req, created_by_id=current_user.id)
    await log_audit_event(
        action="dev_task.created",
        resource_type="dev_task",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="dev_task.created",
        payload={
            "task_id": str(task.id),
            "code": task.code,
            "task_number": task.task_number,
            "parent_task_id": str(task.parent_task_id) if task.parent_task_id else None,
            "slice_name": task.slice_name,
            "title": task.title,
            "task_type": task.task_type,
            "priority": task.priority,
            "status": task.status,
            "workspace_id": str(workspace_id),
        },
    )
    return DevTaskResponse.model_validate(task)


@router.get("", response_model=DevTaskListResponse)
async def list_all(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    task_status: str | None = Query(default=None, alias="status", description="Filtrar por status"),
    priority: str | None = Query(default=None, description="Filtrar por prioridade"),
    slice_name: str | None = Query(default=None, description="Filtrar por fatia vertical (slice)"),
    task_type: str | None = Query(default=None, description="Filtrar por tipo de tarefa"),
    project_id: uuid.UUID | None = Query(default=None, description="Filtrar por ID do projeto"),
    project: str | None = Query(default=None, description="Filtrar por UUID, slug ou domínio do projeto"),
    parent_task_id: uuid.UUID | None = Query(default=None, description="Filtrar subtarefas de uma Tarefa-Mãe"),
    root_only: bool = Query(default=True, description="Oculta subtarefas na listagem raiz quando true"),
    limit: int = Query(default=50, ge=1, le=100, description="Quantidade por página"),
    offset: int = Query(default=0, ge=0, description="Deslocamento para paginação"),
) -> DevTaskListResponse:
    _ = membership
    resolved_project_id = project_id
    if resolved_project_id is None and project and project.strip():
        resolved_project_id = await resolve_project_ref_for_dev_task(session, workspace_id, project)
        if resolved_project_id is None:
            return DevTaskListResponse(items=[], total=0)
    items, total = await list_dev_tasks(
        session=session,
        workspace_id=workspace_id,
        status=task_status,
        priority=priority,
        slice_name=slice_name,
        task_type=task_type,
        project_id=resolved_project_id,
        parent_task_id=parent_task_id,
        root_only=root_only,
        limit=limit,
        offset=offset,
    )
    return DevTaskListResponse(
        items=[DevTaskResponse.model_validate(i) for i in items],
        total=total,
    )


@router.get("/counts", response_model=DevTaskStageCountsResponse)
async def stage_counts(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    root_only: bool = Query(default=True, description="Conta apenas tarefas-raiz quando true"),
) -> DevTaskStageCountsResponse:
    _ = membership
    counts = await get_dev_task_stage_counts(
        session=session,
        workspace_id=workspace_id,
        root_only=root_only,
    )
    return DevTaskStageCountsResponse(**counts)


@router.post("/promote-release", response_model=DevTaskPromoteReleaseResponse)
async def promote_release(
    workspace_id: uuid.UUID,
    req: DevTaskPromoteRelease,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskPromoteReleaseResponse:
    _ = membership
    promoted = await promote_release_tasks(session=session, workspace_id=workspace_id, req=req)
    return DevTaskPromoteReleaseResponse(
        promoted_count=len(promoted),
        promoted_codes=[t.code for t in promoted],
        items=[DevTaskResponse.model_validate(t) for t in promoted],
    )


@router.post("/consolidate", response_model=DevTaskResponse, status_code=status.HTTP_201_CREATED)
async def consolidate(
    workspace_id: uuid.UUID,
    req: DevTaskConsolidate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskResponse:
    _ = membership
    task = await consolidate_dev_tasks(
        session=session,
        workspace_id=workspace_id,
        req=req,
        created_by_id=current_user.id,
    )
    await log_audit_event(
        action="dev_task.consolidated",
        resource_type="dev_task",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return DevTaskResponse.model_validate(task)


@router.get("/auto-dispatch-settings", response_model=DevTaskAutoDispatchSettingsResponse)
async def read_auto_dispatch_settings(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskAutoDispatchSettingsResponse:
    _ = membership
    return await get_auto_dispatch_settings(session, workspace_id)


@router.put("/auto-dispatch-settings", response_model=DevTaskAutoDispatchSettingsResponse)
async def write_auto_dispatch_settings(
    workspace_id: uuid.UUID,
    req: DevTaskAutoDispatchSettingsUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskAutoDispatchSettingsResponse:
    _ = membership
    return await update_auto_dispatch_settings(
        session,
        workspace_id,
        req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.get("/whatsapp-groups", response_model=list[DevTaskWhatsAppGroupResponse])
async def list_configured_whatsapp_groups(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[DevTaskWhatsAppGroupResponse]:
    _ = membership
    return await list_whatsapp_groups(session, workspace_id)


@router.get("/whatsapp-groups/available-groups", response_model=list[DevTaskWhatsAppAvailableGroupItem])
async def list_discoverable_whatsapp_groups(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    instance_id: uuid.UUID = Query(..., description="ID da instância WhatsApp para consultar grupos"),
) -> list[DevTaskWhatsAppAvailableGroupItem]:
    _ = membership
    return await list_available_whatsapp_groups(session, workspace_id, instance_id)


@router.post("/whatsapp-groups", response_model=DevTaskWhatsAppGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_configured_whatsapp_group(
    workspace_id: uuid.UUID,
    req: DevTaskWhatsAppGroupCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.OWNER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskWhatsAppGroupResponse:
    _ = membership
    return await create_whatsapp_group(
        session,
        workspace_id,
        req,
        created_by_id=current_user.id,
    )


@router.patch("/whatsapp-groups/{group_id}", response_model=DevTaskWhatsAppGroupResponse)
async def update_configured_whatsapp_group(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: DevTaskWhatsAppGroupUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.OWNER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskWhatsAppGroupResponse:
    _ = membership
    return await update_whatsapp_group(session, workspace_id, group_id, req)


@router.delete("/whatsapp-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_configured_whatsapp_group(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.OWNER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_whatsapp_group(session, workspace_id, group_id)


@router.post("/whatsapp-groups/{group_id}/test", response_model=DevTaskWhatsAppTestSendResponse)
async def test_configured_whatsapp_group(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.OWNER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: DevTaskWhatsAppTestSendRequest | None = Body(default=None),
) -> DevTaskWhatsAppTestSendResponse:
    _ = membership
    return await send_test_whatsapp_group_message(
        session,
        workspace_id,
        group_id,
        custom_message=req.message if req else None,
    )


@router.get("/{task_id}", response_model=DevTaskResponse)
async def get_by_id(
    workspace_id: uuid.UUID,
    task_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    return DevTaskResponse.model_validate(task)


@router.patch("/{task_id}", response_model=DevTaskResponse)
async def update(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await update_dev_task(session, workspace_id, task_id, req)
    return DevTaskResponse.model_validate(task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_item(
    workspace_id: uuid.UUID,
    task_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if (
        membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
        and normalize_dev_task_status(task.status)
        not in (DevTaskStatus.DRAFT.value, DevTaskStatus.NEW.value)
    ):
        raise AppException(
            message="Apenas administradores ou proprietários podem excluir tarefas após '1. Aberta' (draft/new).",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    await delete_dev_task(session, workspace_id, task.id)


@router.post("/{task_id}/confirm-new", response_model=DevTaskResponse)
async def confirm_new(
    workspace_id: uuid.UUID,
    task_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: Annotated[DevTaskConfirmNew | None, Body()] = None,
) -> DevTaskResponse:
    _ = membership
    author = (req.author if req and req.author else None) or current_user.email or "Operador"
    task = await confirm_new_dev_task(
        session,
        workspace_id,
        task_id,
        author=author,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/interview", response_model=DevTaskResponse)
async def start_interview(
    workspace_id: uuid.UUID,
    task_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await start_interview_dev_task(
        session,
        workspace_id,
        task_id,
        author=current_user.email or "agent",
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/reopen-interview", response_model=DevTaskResponse)
async def reopen_interview(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskReopenInterview,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await reopen_interview_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/interview/compile", response_model=DevTaskCompileInterviewResponse)
async def compile_interview(
    workspace_id: uuid.UUID,
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: Annotated[DevTaskCompileInterviewRequest | None, Body()] = None,
) -> DevTaskCompileInterviewResponse:
    _ = membership
    return await compile_dev_task_interview(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req or DevTaskCompileInterviewRequest(),
        user_id=current_user.id,
    )


@router.post("/{task_id}/interview/terminal", response_model=DevTaskInterviewTerminalResponse)
async def start_interview_terminal(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskInterviewTerminalRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskInterviewTerminalResponse:
    if not member_can_use_module(membership, "terminal"):
        raise module_access_restricted()
    result = await start_interview_terminal_session(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    await log_audit_event(
        action="dev_task.interview_terminal_started",
        resource_type="dev_task",
        resource_id=str(result.task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@router.post("/{task_id}/interview/draft-plan", response_model=DevTaskDraftPlanResponse)
async def draft_plan_from_interview(
    workspace_id: uuid.UUID,
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: Annotated[DevTaskDraftPlanRequest | None, Body()] = None,
) -> DevTaskDraftPlanResponse:
    _ = membership
    return await draft_plan_from_compilation(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req or DevTaskDraftPlanRequest(),
        user_id=current_user.id,
    )


@router.post("/{task_id}/interview/answer-question", response_model=DevTaskAnswerQuestionResponse)
async def answer_interview_question(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskAnswerQuestionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskAnswerQuestionResponse:
    _ = membership
    result = await answer_open_question(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req,
        user_id=current_user.id,
        default_author=current_user.email or "Operador",
    )
    await log_audit_event(
        action="dev_task.question_answered",
        resource_type="dev_task",
        resource_id=str(result.task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@router.post("/{task_id}/self-evaluate", response_model=DevTaskSelfEvaluationResponse)
async def self_evaluate(
    workspace_id: uuid.UUID,
    task_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: Annotated[DevTaskSelfEvaluateRequest | None, Body()] = None,
) -> DevTaskSelfEvaluationResponse:
    _ = membership
    return await self_evaluate_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req or DevTaskSelfEvaluateRequest(),
    )


@router.post("/{task_id}/plan", response_model=DevTaskResponse)
async def plan(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskPlan,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await plan_dev_task(session, workspace_id, task_id, req)
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/claim", response_model=DevTaskResponse)
async def claim(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskClaim,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await claim_dev_task(
        session,
        workspace_id,
        task_id,
        req.agent_name,
        terminal_session_id=req.terminal_session_id,
        agent_conversation_id=req.agent_conversation_id,
        agent_profile=req.agent_profile,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/notes", response_model=DevTaskNoteResponse, status_code=status.HTTP_201_CREATED)
async def add_note(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskNoteCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskNoteResponse:
    _ = membership
    note = await add_dev_task_note(session, workspace_id, task_id, req)
    return DevTaskNoteResponse.model_validate(note)


@router.post("/{task_id}/submit", response_model=DevTaskResponse)
async def submit(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskSubmit,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await submit_dev_task(session=session, workspace_id=workspace_id, task_id=task_id, req=req)
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/approve", response_model=DevTaskResponse)
async def approve(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskApprove,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await approve_dev_task(session=session, workspace_id=workspace_id, task_id=task_id, req=req)
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/return", response_model=DevTaskResponse)
async def return_to_plan(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskReturn,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await return_dev_task(session=session, workspace_id=workspace_id, task_id=task_id, req=req)
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/complete", response_model=DevTaskResponse)
async def complete(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskComplete,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await complete_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        summary=req.summary,
        execute_verification=req.execute_verification,
        dev_commit_sha=req.dev_commit_sha,
        verification_output=req.verification_output,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/fail", response_model=DevTaskResponse)
async def fail(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskFail,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DevTaskResponse:
    _ = membership
    task = await fail_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        reason=req.reason,
        is_blocked=req.is_blocked,
        blocker_details=req.blocker_details,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/execute", response_model=DevTaskExecuteResponse)
async def execute(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskExecuteRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskExecuteResponse:
    result = await execute_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req,
        user_id=current_user.id,
        user_email=current_user.email,
        logged_in_operator=True,
        can_use_terminal=member_can_use_module(membership, "terminal"),
    )
    await log_audit_event(
        action="dev_task.executed",
        resource_type="dev_task",
        resource_id=str(result.task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="dev_task.executed",
        payload={
            "task_id": str(result.task.id),
            "code": result.task.code,
            "agent_profile": result.agent_profile,
            "session_id": result.session_id,
            "cwd": result.cwd,
            "status": result.task.status,
            "workspace_id": str(workspace_id),
        },
    )
    return result


@router.post("/{task_id}/cancel-execution", response_model=DevTaskResponse)
async def cancel_execution(
    workspace_id: uuid.UUID,
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskResponse:
    """Tira a tarefa da fila remota ou encerra a sessão no servidor de execução."""
    _ = membership
    task = await cancel_remote_execution(session, workspace_id, task_id, actor=current_user.email)
    await log_audit_event(
        action="dev_task.execution_cancelled",
        resource_type="dev_task",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return DevTaskResponse.model_validate(task)


@router.post("/{task_id}/resume-conversation", response_model=DevTaskResumeConversationResponse)
async def resume_conversation(
    workspace_id: uuid.UUID,
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    req: Annotated[DevTaskResumeConversationRequest | None, Body()] = None,
) -> DevTaskResumeConversationResponse:
    if not member_can_use_module(membership, "terminal"):
        raise module_access_restricted()
    result = await resume_dev_task_conversation(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req or DevTaskResumeConversationRequest(),
        user_id=current_user.id,
        user_email=current_user.email,
    )
    await log_audit_event(
        action="dev_task.conversation_resumed",
        resource_type="dev_task",
        resource_id=str(result.task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@router.post("/{task_id}/escalate", response_model=DevTaskResponse)
async def escalate(
    workspace_id: uuid.UUID,
    task_id: str,
    req: DevTaskEscalateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskResponse:
    _ = membership
    task = await escalate_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        reason=req.reason,
        author=req.author or current_user.full_name or current_user.email,
    )
    await log_audit_event(
        action="dev_task.escalated_to_full",
        resource_type="dev_task",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return DevTaskResponse.model_validate(task)


extra_routers: list[tuple[str, APIRouter]] = [
    (settings.API_V1_STR, solicitations_router),
]
