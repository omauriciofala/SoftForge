from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TicketsCategoryBase(BaseModel):
    code: str
    name: str
    is_active: bool = True
    description: str | None = None


class TicketsCategoryCreate(TicketsCategoryBase):
    pass


class TicketsCategoryUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    is_active: bool | None = None
    description: str | None = None


class TicketsCategoryRead(TicketsCategoryBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsSegmentBase(BaseModel):
    code: str = "SEG-01"
    name: str
    category_type: str = "B2B"
    sla_hours: int = 8
    is_active: bool = True
    description: str | None = None


class TicketsSegmentCreate(TicketsSegmentBase):
    pass


class TicketsSegmentUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    category_type: str | None = None
    sla_hours: int | None = None
    is_active: bool | None = None
    description: str | None = None


class TicketsSegmentRead(TicketsSegmentBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsChannelBase(BaseModel):
    code: str = "CH-01"
    name: str
    default_sla_hours: int = 8
    is_active: bool = True
    description: str | None = None


class TicketsChannelCreate(TicketsChannelBase):
    pass


class TicketsChannelUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    default_sla_hours: int | None = None
    is_active: bool | None = None
    description: str | None = None


class TicketsChannelRead(TicketsChannelBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsStatusConfigBase(BaseModel):
    scope: str = "TICKET"  # TICKET | FIELD_OCCUR | TASK
    code: str
    name: str
    stage_key: str = "OPEN"
    color_tone: str = "blue"
    is_final: bool = False
    is_active: bool = True
    sort_order: int = 1


class TicketsStatusConfigCreate(TicketsStatusConfigBase):
    pass


class TicketsStatusConfigUpdate(BaseModel):
    scope: str | None = None
    code: str | None = None
    name: str | None = None
    stage_key: str | None = None
    color_tone: str | None = None
    is_final: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class TicketsStatusConfigRead(TicketsStatusConfigBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsTaskTemplateBase(BaseModel):
    code: str = "TPL-01"
    title: str
    category: str = "BACKOFFICE"
    default_priority: str = "NORMAL"
    estimated_minutes: int = 60
    prompt_instructions: str | None = None
    checklist_items: list[str] = Field(default_factory=list)
    is_active: bool = True


class TicketsTaskTemplateCreate(TicketsTaskTemplateBase):
    pass


class TicketsTaskTemplateUpdate(BaseModel):
    code: str | None = None
    title: str | None = None
    category: str | None = None
    default_priority: str | None = None
    estimated_minutes: int | None = None
    prompt_instructions: str | None = None
    checklist_items: list[str] | None = None
    is_active: bool | None = None


class TicketsTaskTemplateRead(TicketsTaskTemplateBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsTimelineEventCreate(BaseModel):
    event_type: str = "COMMENT"
    author_name: str | None = None
    message: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TicketsTimelineEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    ticket_id: uuid.UUID
    event_type: str
    author_name: str | None = None
    message: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TicketsItemCreate(BaseModel):
    protocol: str | None = None
    title: str
    description: str | None = None
    status: str = "OPEN"
    priority: str = "NORMAL"
    segment_id: uuid.UUID | None = None
    channel_id: uuid.UUID | None = None
    customer_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    assigned_person_id: uuid.UUID | None = None
    pop_a_depot_id: uuid.UUID | None = None
    pop_b_depot_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    external_protocols: dict[str, Any] = Field(default_factory=dict)
    sla_due_at: datetime | None = None
    notes: str | None = None
    dispatch_field_occur: bool = False
    create_backoffice_task: bool = False
    technician_person_id: uuid.UUID | None = None


class TicketsItemUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    status: str | None = None
    priority: str | None = None
    segment_id: uuid.UUID | None = None
    channel_id: uuid.UUID | None = None
    customer_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    assigned_person_id: uuid.UUID | None = None
    pop_a_depot_id: uuid.UUID | None = None
    pop_b_depot_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    external_protocols: dict[str, Any] | None = None
    sla_due_at: datetime | None = None
    notes: str | None = None


class TicketsItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    title: str
    description: str | None = None
    status: str
    priority: str
    segment_id: uuid.UUID | None = None
    segment_name: str | None = None
    channel_id: uuid.UUID | None = None
    channel_name: str | None = None
    customer_person_id: uuid.UUID | None = None
    customer_name: str | None = None
    requester_person_id: uuid.UUID | None = None
    requester_name: str | None = None
    assigned_person_id: uuid.UUID | None = None
    assigned_name: str | None = None
    pop_a_depot_id: uuid.UUID | None = None
    pop_a_name: str | None = None
    pop_b_depot_id: uuid.UUID | None = None
    pop_b_name: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    external_protocols: dict[str, Any] = Field(default_factory=dict)
    sla_due_at: datetime | None = None
    closed_at: datetime | None = None
    created_by_name: str | None = None
    notes: str | None = None
    occurs_count: int = 0
    tasks_count: int = 0
    timeline: list[TicketsTimelineEventRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TicketsBackofficeTaskCreate(BaseModel):
    protocol: str | None = None
    ticket_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    title: str
    description: str | None = None
    prompt_text: str | None = None
    status: str = "OPEN"
    priority: str = "NORMAL"
    assigned_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    due_date: date | None = None
    notes: str | None = None


class TicketsBackofficeTaskUpdate(BaseModel):
    ticket_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    title: str | None = None
    description: str | None = None
    prompt_text: str | None = None
    status: str | None = None
    priority: str | None = None
    assigned_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    due_date: date | None = None
    notes: str | None = None


class TicketsBackofficeTaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    ticket_id: uuid.UUID | None = None
    ticket_protocol: str | None = None
    template_id: uuid.UUID | None = None
    template_title: str | None = None
    title: str
    description: str | None = None
    prompt_text: str | None = None
    status: str
    priority: str
    assigned_person_id: uuid.UUID | None = None
    assigned_name: str | None = None
    requester_person_id: uuid.UUID | None = None
    requester_name: str | None = None
    due_date: date | None = None
    completed_at: datetime | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class TicketsFieldOccurCreate(BaseModel):
    protocol: str | None = None
    ticket_id: uuid.UUID | None = None
    title: str
    description: str | None = None
    stage: str = "MOBILIZED"
    priority: str = "NORMAL"
    technician_person_id: uuid.UUID | None = None
    depot_id: uuid.UUID | None = None
    segment_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    is_fast_dispatch: bool = False
    rfo_summary: str | None = None


class TicketsFieldOccurUpdate(BaseModel):
    ticket_id: uuid.UUID | None = None
    title: str | None = None
    description: str | None = None
    stage: str | None = None
    priority: str | None = None
    technician_person_id: uuid.UUID | None = None
    depot_id: uuid.UUID | None = None
    segment_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    is_fast_dispatch: bool | None = None
    cancel_reason: str | None = None
    rfo_summary: str | None = None


class TicketsFieldOccurApplyMaterial(BaseModel):
    material_id: uuid.UUID
    depot_id: uuid.UUID | None = None
    quantity: float = 1.0
    serial_number: str | None = None
    notes: str | None = None


class TicketsFieldOccurRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    ticket_id: uuid.UUID | None = None
    ticket_protocol: str | None = None
    title: str
    description: str | None = None
    stage: str
    priority: str
    technician_person_id: uuid.UUID | None = None
    technician_name: str | None = None
    depot_id: uuid.UUID | None = None
    depot_name: str | None = None
    segment_id: uuid.UUID | None = None
    segment_name: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    is_fast_dispatch: bool = False
    mobilized_at: datetime | None = None
    displaced_at: datetime | None = None
    arrived_at: datetime | None = None
    closed_at: datetime | None = None
    cancel_reason: str | None = None
    applied_materials: list[dict[str, Any]] = Field(default_factory=list)
    rfo_summary: str | None = None
    created_at: datetime
    updated_at: datetime


class TicketsOfsImportLine(BaseModel):
    protocol: str | None = None
    title: str
    city: str | None = None
    state: str | None = None
    segment_code: str | None = None
    priority: str = "HIGH"
    dispatch_field_occur: bool = True


class TicketsOfsImportPayload(BaseModel):
    items: list[TicketsOfsImportLine]


class TicketsKpisSummary(BaseModel):
    tickets_total: int = 0
    tickets_open: int = 0
    tickets_in_progress: int = 0
    tickets_closed: int = 0
    tickets_critical: int = 0
    tasks_total: int = 0
    tasks_open: int = 0
    tasks_in_progress: int = 0
    tasks_completed: int = 0
    occurs_total: int = 0
    occurs_mobilized: int = 0
    occurs_displaced: int = 0
    occurs_resolving: int = 0
    occurs_closed: int = 0


class TicketsRefOption(BaseModel):
    id: uuid.UUID
    name: str
    subtitle: str | None = None
    is_customer: bool = False
    is_requester: bool = False
    requester_person_id: uuid.UUID | None = None


class TicketsBootstrapResponse(BaseModel):
    kpis: TicketsKpisSummary
    categories: list[TicketsCategoryRead] = Field(default_factory=list)
    segments: list[TicketsSegmentRead]
    channels: list[TicketsChannelRead]
    status_configs: list[TicketsStatusConfigRead]
    task_templates: list[TicketsTaskTemplateRead]
    tickets: list[TicketsItemRead]
    tasks: list[TicketsBackofficeTaskRead]
    field_occurs: list[TicketsFieldOccurRead]
    persons: list[TicketsRefOption]
    depots: list[TicketsRefOption]
    materials: list[TicketsRefOption]
