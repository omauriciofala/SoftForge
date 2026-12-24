from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.storage.cloud_tier import ensure_file_local_hydrated
from src.slices.storage.core_io import build_efficient_file_response
from src.slices.tickets import pops_service, rdo_service
from src.slices.tickets import service as tickets_service
from src.slices.tickets.models import TicketsEvidenceClassification
from src.slices.tickets.schemas import (
    TicketsAppliedServiceCreate,
    TicketsAppliedServiceRead,
    TicketsAppliedServiceUpdate,
    TicketsBackofficeTaskCreate,
    TicketsBackofficeTaskRead,
    TicketsBackofficeTaskUpdate,
    TicketsBootstrapResponse,
    TicketsCategoryCreate,
    TicketsCategoryRead,
    TicketsCategoryUpdate,
    TicketsChannelCreate,
    TicketsChannelRead,
    TicketsChannelUpdate,
    TicketsEvidenceClassificationCreate,
    TicketsEvidenceClassificationRead,
    TicketsEvidenceClassificationUpdate,
    TicketsFieldOccurApplyMaterial,
    TicketsFieldOccurCreate,
    TicketsFieldOccurRead,
    TicketsFieldOccurUpdate,
    TicketsItemCreate,
    TicketsItemRead,
    TicketsItemUpdate,
    TicketsOfsImportPayload,
    TicketsPopCreate,
    TicketsPopEquipmentCreate,
    TicketsPopEquipmentRead,
    TicketsPopEquipmentTypeCreate,
    TicketsPopEquipmentTypeRead,
    TicketsPopEquipmentTypeUpdate,
    TicketsPopEquipmentUpdate,
    TicketsPopPointCreate,
    TicketsPopPointRead,
    TicketsPopPointUpdate,
    TicketsPopRead,
    TicketsPopsBootstrapResponse,
    TicketsPopUpdate,
    TicketsRdoReportResponse,
    TicketsSegmentCreate,
    TicketsSegmentRead,
    TicketsSegmentUpdate,
    TicketsStatusConfigCreate,
    TicketsStatusConfigRead,
    TicketsStatusConfigUpdate,
    TicketsTaskTemplateCreate,
    TicketsTaskTemplateRead,
    TicketsTaskTemplateUpdate,
    TicketsTimelineEventCreate,
    TicketsTimelineEventRead,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    tags=["Tickets (Chamados, Tarefas de BackOffice, Acionamentos de Campo FSM & Cadastros)"],
)

ws_router = APIRouter(
    prefix="/workspaces/{workspace_id}/tickets",
)

public_router = APIRouter(
    prefix="/tickets/public",
)


@ws_router.get("/bootstrap", response_model=TicketsBootstrapResponse)
async def get_tickets_bootstrap_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> TicketsBootstrapResponse:
    _ = membership
    return await tickets_service.get_tickets_bootstrap(db, workspace_id)


# 1. Chamados (Tickets)
@ws_router.post("/items", response_model=TicketsItemRead)
async def create_ticket_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsItemCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsItemRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    item = await tickets_service.create_ticket(
        db, workspace_id, payload, author_name=author_name
    )
    return TicketsItemRead.model_validate(item)


@ws_router.put("/items/{ticket_id}", response_model=TicketsItemRead)
async def update_ticket_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsItemUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsItemRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    item = await tickets_service.update_ticket(
        db, workspace_id, ticket_id, payload, author_name=author_name
    )
    return TicketsItemRead.model_validate(item)


@ws_router.delete("/items/{ticket_id}", status_code=204)
async def delete_ticket_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_ticket(db, workspace_id, ticket_id)


@ws_router.post("/items/{ticket_id}/timeline", response_model=TicketsTimelineEventRead)
async def add_ticket_timeline_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsTimelineEventRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    ev = await tickets_service.add_ticket_timeline_event(
        db, workspace_id, ticket_id, payload, author_name=author_name
    )
    ec_map: dict[uuid.UUID, TicketsEvidenceClassification] = {}
    if ev.evidence_classification_id:
        ec = await db.get(TicketsEvidenceClassification, ev.evidence_classification_id)
        if ec and ec.workspace_id == workspace_id:
            ec_map[ec.id] = ec
    return rdo_service.serialize_timeline_event(ev, ec_map)


@ws_router.get("/items/{ticket_id}/rdo", response_model=TicketsRdoReportResponse)
async def get_ticket_rdo_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> TicketsRdoReportResponse:
    _ = membership
    return await rdo_service.get_ticket_rdo_report(
        db, workspace_id, ticket_id, include_internal=True
    )


# 1b. Serviços Aplicados ao Chamado (LPU / Mão de Obra)
@ws_router.get("/items/{ticket_id}/services", response_model=list[TicketsAppliedServiceRead])
async def list_applied_services_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[TicketsAppliedServiceRead]:
    _ = membership
    return await rdo_service.list_applied_services(db, workspace_id, ticket_id)


@ws_router.post("/items/{ticket_id}/services", response_model=TicketsAppliedServiceRead)
async def create_applied_service_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsAppliedServiceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsAppliedServiceRead:
    _ = membership
    return await rdo_service.create_applied_service(db, workspace_id, ticket_id, payload)


@ws_router.put(
    "/items/{ticket_id}/services/{applied_service_id}",
    response_model=TicketsAppliedServiceRead,
)
async def update_applied_service_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    applied_service_id: uuid.UUID,
    payload: TicketsAppliedServiceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsAppliedServiceRead:
    _ = membership
    return await rdo_service.update_applied_service(
        db, workspace_id, ticket_id, applied_service_id, payload
    )


@ws_router.delete("/items/{ticket_id}/services/{applied_service_id}", status_code=204)
async def delete_applied_service_endpoint(
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    applied_service_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await rdo_service.delete_applied_service(db, workspace_id, ticket_id, applied_service_id)


# 2. Tarefas de BackOffice (Tasks)
@ws_router.post("/tasks", response_model=TicketsBackofficeTaskRead)
async def create_backoffice_task_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsBackofficeTaskCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsBackofficeTaskRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    task = await tickets_service.create_backoffice_task(
        db, workspace_id, payload, author_name=author_name
    )
    return TicketsBackofficeTaskRead.model_validate(task)


@ws_router.put("/tasks/{task_id}", response_model=TicketsBackofficeTaskRead)
async def update_backoffice_task_endpoint(
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TicketsBackofficeTaskUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsBackofficeTaskRead:
    _ = membership
    task = await tickets_service.update_backoffice_task(db, workspace_id, task_id, payload)
    return TicketsBackofficeTaskRead.model_validate(task)


@ws_router.delete("/tasks/{task_id}", status_code=204)
async def delete_backoffice_task_endpoint(
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_backoffice_task(db, workspace_id, task_id)


@ws_router.post("/tasks/{task_id}/timeline", response_model=TicketsTimelineEventRead)
async def add_task_timeline_endpoint(
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsTimelineEventRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    return await rdo_service.add_task_timeline_event(
        db, workspace_id, task_id, payload, author_name=author_name
    )


# 3. Acionamentos de Campo (Field Occurs / FSM)
@ws_router.post("/occurs", response_model=TicketsFieldOccurRead)
async def create_field_occur_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsFieldOccurCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsFieldOccurRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    occur = await tickets_service.create_field_occur(
        db, workspace_id, payload, author_name=author_name
    )
    return TicketsFieldOccurRead.model_validate(occur)


@ws_router.put("/occurs/{occur_id}", response_model=TicketsFieldOccurRead)
async def update_field_occur_endpoint(
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsFieldOccurUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsFieldOccurRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    occur = await tickets_service.update_field_occur(
        db, workspace_id, occur_id, payload, author_name=author_name
    )
    return TicketsFieldOccurRead.model_validate(occur)


@ws_router.post("/occurs/{occur_id}/apply-material", response_model=TicketsFieldOccurRead)
async def apply_material_to_occur_endpoint(
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsFieldOccurApplyMaterial,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsFieldOccurRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    occur = await tickets_service.apply_material_to_field_occur(
        db, workspace_id, occur_id, payload, author_name=author_name
    )
    return TicketsFieldOccurRead.model_validate(occur)


@ws_router.delete("/occurs/{occur_id}", status_code=204)
async def delete_field_occur_endpoint(
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_field_occur(db, workspace_id, occur_id)


@ws_router.post("/occurs/{occur_id}/timeline", response_model=TicketsTimelineEventRead)
async def add_occur_timeline_endpoint(
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsTimelineEventRead:
    _ = membership
    author_name = current_user.full_name or current_user.email
    return await rdo_service.add_occur_timeline_event(
        db, workspace_id, occur_id, payload, author_name=author_name
    )


# 4. Cadastros Auxiliares: Categorias / Tipos de Rede, Segmentos & Classificações de Evidências
@ws_router.get(
    "/evidence-classifications",
    response_model=list[TicketsEvidenceClassificationRead],
)
async def list_evidence_classifications_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[TicketsEvidenceClassificationRead]:
    _ = membership
    return await rdo_service.list_evidence_classifications(db, workspace_id)


@ws_router.post(
    "/evidence-classifications",
    response_model=TicketsEvidenceClassificationRead,
)
async def create_evidence_classification_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsEvidenceClassificationCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsEvidenceClassificationRead:
    _ = membership
    return await rdo_service.create_evidence_classification(db, workspace_id, payload)


@ws_router.put(
    "/evidence-classifications/{classification_id}",
    response_model=TicketsEvidenceClassificationRead,
)
async def update_evidence_classification_endpoint(
    workspace_id: uuid.UUID,
    classification_id: uuid.UUID,
    payload: TicketsEvidenceClassificationUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsEvidenceClassificationRead:
    _ = membership
    return await rdo_service.update_evidence_classification(
        db, workspace_id, classification_id, payload
    )


@ws_router.delete("/evidence-classifications/{classification_id}", status_code=204)
async def delete_evidence_classification_endpoint(
    workspace_id: uuid.UUID,
    classification_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await rdo_service.delete_evidence_classification(db, workspace_id, classification_id)


@ws_router.post("/categories", response_model=TicketsCategoryRead)
async def create_category_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsCategoryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsCategoryRead:
    _ = membership
    cat = await tickets_service.create_category(db, workspace_id, payload)
    return TicketsCategoryRead.model_validate(cat)


@ws_router.put("/categories/{category_id}", response_model=TicketsCategoryRead)
async def update_category_endpoint(
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: TicketsCategoryUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsCategoryRead:
    _ = membership
    cat = await tickets_service.update_category(db, workspace_id, category_id, payload)
    return TicketsCategoryRead.model_validate(cat)


@ws_router.delete("/categories/{category_id}", status_code=204)
async def delete_category_endpoint(
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_category(db, workspace_id, category_id)


@ws_router.post("/segments", response_model=TicketsSegmentRead)
async def create_segment_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsSegmentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsSegmentRead:
    _ = membership
    s = await tickets_service.create_segment(db, workspace_id, payload)
    return TicketsSegmentRead.model_validate(s)


@ws_router.put("/segments/{segment_id}", response_model=TicketsSegmentRead)
async def update_segment_endpoint(
    workspace_id: uuid.UUID,
    segment_id: uuid.UUID,
    payload: TicketsSegmentUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsSegmentRead:
    _ = membership
    s = await tickets_service.update_segment(db, workspace_id, segment_id, payload)
    return TicketsSegmentRead.model_validate(s)


@ws_router.delete("/segments/{segment_id}", status_code=204)
async def delete_segment_endpoint(
    workspace_id: uuid.UUID,
    segment_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_segment(db, workspace_id, segment_id)


# 5. Cadastros Auxiliares: Canais de Atendimento & SLA
@ws_router.post("/channels", response_model=TicketsChannelRead)
async def create_channel_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsChannelCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsChannelRead:
    _ = membership
    c = await tickets_service.create_channel(db, workspace_id, payload)
    return TicketsChannelRead.model_validate(c)


@ws_router.put("/channels/{channel_id}", response_model=TicketsChannelRead)
async def update_channel_endpoint(
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    payload: TicketsChannelUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsChannelRead:
    _ = membership
    c = await tickets_service.update_channel(db, workspace_id, channel_id, payload)
    return TicketsChannelRead.model_validate(c)


@ws_router.delete("/channels/{channel_id}", status_code=204)
async def delete_channel_endpoint(
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_channel(db, workspace_id, channel_id)


# 6. Cadastros Auxiliares: Status de Chamados & Campo (FSM)
@ws_router.post("/status-configs", response_model=TicketsStatusConfigRead)
async def create_status_config_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsStatusConfigCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsStatusConfigRead:
    _ = membership
    st = await tickets_service.create_status_config(db, workspace_id, payload)
    return TicketsStatusConfigRead.model_validate(st)


@ws_router.put("/status-configs/{status_id}", response_model=TicketsStatusConfigRead)
async def update_status_config_endpoint(
    workspace_id: uuid.UUID,
    status_id: uuid.UUID,
    payload: TicketsStatusConfigUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsStatusConfigRead:
    _ = membership
    st = await tickets_service.update_status_config(db, workspace_id, status_id, payload)
    return TicketsStatusConfigRead.model_validate(st)


@ws_router.delete("/status-configs/{status_id}", status_code=204)
async def delete_status_config_endpoint(
    workspace_id: uuid.UUID,
    status_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_status_config(db, workspace_id, status_id)


# 7. Cadastros Auxiliares: Templates de Tarefas & Prompts
@ws_router.post("/task-templates", response_model=TicketsTaskTemplateRead)
async def create_task_template_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsTaskTemplateCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsTaskTemplateRead:
    _ = membership
    tp = await tickets_service.create_task_template(db, workspace_id, payload)
    return TicketsTaskTemplateRead.model_validate(tp)


@ws_router.put("/task-templates/{template_id}", response_model=TicketsTaskTemplateRead)
async def update_task_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    payload: TicketsTaskTemplateUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsTaskTemplateRead:
    _ = membership
    tp = await tickets_service.update_task_template(db, workspace_id, template_id, payload)
    return TicketsTaskTemplateRead.model_validate(tp)


@ws_router.delete("/task-templates/{template_id}", status_code=204)
async def delete_task_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await tickets_service.delete_task_template(db, workspace_id, template_id)


# 8. Importação em Lote OFS
@ws_router.post("/import-ofs")
async def import_ofs_batch_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsOfsImportPayload,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, int]:
    _ = membership
    author_name = current_user.full_name or current_user.email
    return await tickets_service.import_ofs_batch(
        db, workspace_id, payload, author_name=author_name
    )


# 9. POPs, Pontos de Presença & Equipamentos (Onda 1)
@ws_router.get("/pops/bootstrap", response_model=TicketsPopsBootstrapResponse)
async def get_pops_bootstrap_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> TicketsPopsBootstrapResponse:
    _ = membership
    return await pops_service.get_pops_bootstrap(db, workspace_id)


@ws_router.post("/pops", response_model=TicketsPopRead)
async def create_pop_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsPopCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopRead:
    _ = membership
    return await pops_service.create_pop(db, workspace_id, payload)


@ws_router.put("/pops/{pop_id}", response_model=TicketsPopRead)
async def update_pop_endpoint(
    workspace_id: uuid.UUID,
    pop_id: uuid.UUID,
    payload: TicketsPopUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopRead:
    _ = membership
    return await pops_service.update_pop(db, workspace_id, pop_id, payload)


@ws_router.delete("/pops/{pop_id}", status_code=204)
async def delete_pop_endpoint(
    workspace_id: uuid.UUID,
    pop_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await pops_service.delete_pop(db, workspace_id, pop_id)


@ws_router.post("/pop-points", response_model=TicketsPopPointRead)
async def create_pop_point_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsPopPointCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopPointRead:
    _ = membership
    return await pops_service.create_pop_point(db, workspace_id, payload)


@ws_router.put("/pop-points/{pop_point_id}", response_model=TicketsPopPointRead)
async def update_pop_point_endpoint(
    workspace_id: uuid.UUID,
    pop_point_id: uuid.UUID,
    payload: TicketsPopPointUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopPointRead:
    _ = membership
    return await pops_service.update_pop_point(db, workspace_id, pop_point_id, payload)


@ws_router.delete("/pop-points/{pop_point_id}", status_code=204)
async def delete_pop_point_endpoint(
    workspace_id: uuid.UUID,
    pop_point_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await pops_service.delete_pop_point(db, workspace_id, pop_point_id)


@ws_router.post("/pop-equipment-types", response_model=TicketsPopEquipmentTypeRead)
async def create_pop_equipment_type_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsPopEquipmentTypeCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopEquipmentTypeRead:
    _ = membership
    return await pops_service.create_pop_equipment_type(db, workspace_id, payload)


@ws_router.put("/pop-equipment-types/{type_id}", response_model=TicketsPopEquipmentTypeRead)
async def update_pop_equipment_type_endpoint(
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    payload: TicketsPopEquipmentTypeUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopEquipmentTypeRead:
    _ = membership
    return await pops_service.update_pop_equipment_type(db, workspace_id, type_id, payload)


@ws_router.delete("/pop-equipment-types/{type_id}", status_code=204)
async def delete_pop_equipment_type_endpoint(
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await pops_service.delete_pop_equipment_type(db, workspace_id, type_id)


@ws_router.post("/pop-equipments", response_model=TicketsPopEquipmentRead)
async def create_pop_equipment_endpoint(
    workspace_id: uuid.UUID,
    payload: TicketsPopEquipmentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopEquipmentRead:
    _ = membership
    return await pops_service.create_pop_equipment(db, workspace_id, payload)


@ws_router.put("/pop-equipments/{equipment_id}", response_model=TicketsPopEquipmentRead)
async def update_pop_equipment_endpoint(
    workspace_id: uuid.UUID,
    equipment_id: uuid.UUID,
    payload: TicketsPopEquipmentUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> TicketsPopEquipmentRead:
    _ = membership
    return await pops_service.update_pop_equipment(db, workspace_id, equipment_id, payload)


@ws_router.delete("/pop-equipments/{equipment_id}", status_code=204)
async def delete_pop_equipment_endpoint(
    workspace_id: uuid.UUID,
    equipment_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> None:
    _ = membership
    await pops_service.delete_pop_equipment(db, workspace_id, equipment_id)


# 10. RDO Público (sem autenticação via access_code)
@public_router.get(
    "/rdo/{access_code}",
    response_model=TicketsRdoReportResponse,
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="tickets_public_rdo"))
    ],
)
async def get_public_ticket_rdo_endpoint(
    access_code: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TicketsRdoReportResponse:
    return await rdo_service.get_public_ticket_rdo_by_access_code(db, access_code)


@public_router.get(
    "/rdo/{access_code}/attachments/{file_id}",
    summary="Visualizar ou baixar anexo/foto de RDO público",
    dependencies=[
        Depends(
            check_rate_limit(
                requests=180, window_seconds=60, by="ip", action="tickets_public_rdo_attachment"
            )
        )
    ],
)
async def get_public_ticket_rdo_attachment_endpoint(
    access_code: str,
    file_id: uuid.UUID,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool = Query(default=False, description="Se True, serve miniatura WebP quando disponível"),
) -> Response:
    sf = await rdo_service.get_public_rdo_attachment_file(db, access_code, file_id)
    if not thumb:
        sf = await ensure_file_local_hydrated(db, sf, touch_access=True)
    return build_efficient_file_response(
        request,
        sf,
        thumb=thumb,
        cache_control="public, max-age=3600",
    )


router.include_router(ws_router)
router.include_router(public_router)
