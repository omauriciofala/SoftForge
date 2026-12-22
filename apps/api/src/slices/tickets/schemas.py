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


class TicketsEvidenceClassificationBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#06064D", max_length=24)
    icon: str | None = Field(default=None, max_length=50)
    sort_order: int = 0
    is_active: bool = True
    legacy_id: int | None = None


class TicketsEvidenceClassificationCreate(TicketsEvidenceClassificationBase):
    pass


class TicketsEvidenceClassificationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = Field(default=None, max_length=24)
    icon: str | None = Field(default=None, max_length=50)
    sort_order: int | None = None
    is_active: bool | None = None
    legacy_id: int | None = None


class TicketsEvidenceClassificationRead(TicketsEvidenceClassificationBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TicketsAppliedServiceCreate(BaseModel):
    service_id: uuid.UUID | None = None
    worker_id: uuid.UUID | None = None
    service_code: str | None = Field(default=None, max_length=60)
    service_description: str | None = Field(default=None, max_length=300)
    quantity: float = Field(default=1.0, gt=0)
    company_price: float | None = Field(default=None, ge=0)
    worker_price: float | None = Field(default=None, ge=0)
    is_cable_launch: bool = False
    add_worker: bool = True
    legacy_id: int | None = None


class TicketsAppliedServiceUpdate(BaseModel):
    service_id: uuid.UUID | None = None
    worker_id: uuid.UUID | None = None
    service_code: str | None = Field(default=None, max_length=60)
    service_description: str | None = Field(default=None, max_length=300)
    quantity: float | None = Field(default=None, gt=0)
    company_price: float | None = Field(default=None, ge=0)
    worker_price: float | None = Field(default=None, ge=0)
    is_cable_launch: bool | None = None
    add_worker: bool | None = None
    legacy_id: int | None = None


class TicketsAppliedServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    ticket_id: uuid.UUID
    service_id: uuid.UUID | None = None
    service_name: str | None = None
    worker_id: uuid.UUID | None = None
    worker_name: str | None = None
    service_code: str | None = None
    service_description: str
    quantity: float = 1.0
    company_price: float = 0.0
    worker_price: float = 0.0
    total_company: float = 0.0
    total_worker: float = 0.0
    is_cable_launch: bool = False
    add_worker: bool = True
    legacy_id: int | None = None
    created_at: datetime
    updated_at: datetime


class TicketsTimelineEventCreate(BaseModel):
    event_type: str = "COMMENT"
    author_name: str | None = None
    message: str
    is_internal: bool = False
    evidence_classification_id: uuid.UUID | None = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TicketsTimelineEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    ticket_id: uuid.UUID | None = None
    field_occur_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    event_type: str
    author_name: str | None = None
    message: str
    is_internal: bool = False
    evidence_classification_id: uuid.UUID | None = None
    evidence_classification_name: str | None = None
    evidence_classification_color: str | None = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TicketsItemCreate(BaseModel):
    protocol: str | None = None
    access_code: str | None = Field(default=None, max_length=32)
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
    pop_a_point_id: uuid.UUID | None = None
    pop_b_point_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    gps_lat: str | None = Field(default=None, max_length=35)
    gps_lng: str | None = Field(default=None, max_length=35)
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    rfo_reason: str | None = None
    rfo_cause: str | None = None
    rfo_tasks: str | None = None
    rfo_date_start: datetime | None = None
    rfo_date_end: datetime | None = None
    rfo_date_validated: datetime | None = None
    closing_description: str | None = None
    external_protocols: dict[str, Any] = Field(default_factory=dict)
    sla_due_at: datetime | None = None
    notes: str | None = None
    dispatch_field_occur: bool = False
    create_backoffice_task: bool = False
    technician_person_id: uuid.UUID | None = None


class TicketsItemUpdate(BaseModel):
    access_code: str | None = Field(default=None, max_length=32)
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
    pop_a_point_id: uuid.UUID | None = None
    pop_b_point_id: uuid.UUID | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    gps_lat: str | None = Field(default=None, max_length=35)
    gps_lng: str | None = Field(default=None, max_length=35)
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    rfo_reason: str | None = None
    rfo_cause: str | None = None
    rfo_tasks: str | None = None
    rfo_date_start: datetime | None = None
    rfo_date_end: datetime | None = None
    rfo_date_validated: datetime | None = None
    closing_description: str | None = None
    external_protocols: dict[str, Any] | None = None
    sla_due_at: datetime | None = None
    notes: str | None = None


class TicketsItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    access_code: str | None = None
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
    pop_a_point_id: uuid.UUID | None = None
    pop_a_point_name: str | None = None
    pop_b_point_id: uuid.UUID | None = None
    pop_b_point_name: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    gps_lat: str | None = None
    gps_lng: str | None = None
    facility_type: str | None = None
    equipment_label: str | None = None
    interface_label: str | None = None
    rfo_reason: str | None = None
    rfo_cause: str | None = None
    rfo_tasks: str | None = None
    rfo_date_start: datetime | None = None
    rfo_date_end: datetime | None = None
    rfo_date_validated: datetime | None = None
    closing_description: str | None = None
    external_protocols: dict[str, Any] = Field(default_factory=dict)
    sla_due_at: datetime | None = None
    closed_at: datetime | None = None
    created_by_name: str | None = None
    notes: str | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = None
    occurs_count: int = 0
    tasks_count: int = 0
    applied_services_count: int = 0
    applied_services_total_company: float = 0.0
    applied_services_total_worker: float = 0.0
    attachments_count: int = 0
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
    legacy_id: int | None = None
    legacy_uuid: str | None = None
    timeline: list[TicketsTimelineEventRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TicketsFieldOccurCreate(BaseModel):
    protocol: str | None = None
    access_code: str | None = Field(default=None, max_length=32)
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
    worker_allocations: list[dict[str, Any]] = Field(default_factory=list)
    rfo_summary: str | None = None


class TicketsFieldOccurUpdate(BaseModel):
    access_code: str | None = Field(default=None, max_length=32)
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
    worker_allocations: list[dict[str, Any]] | None = None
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
    access_code: str | None = None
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
    worker_allocations: list[dict[str, Any]] = Field(default_factory=list)
    rfo_summary: str | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = None
    timeline: list[TicketsTimelineEventRead] = Field(default_factory=list)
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
    extra: dict[str, Any] = Field(default_factory=dict)


class TicketsBootstrapResponse(BaseModel):
    kpis: TicketsKpisSummary
    categories: list[TicketsCategoryRead] = Field(default_factory=list)
    segments: list[TicketsSegmentRead]
    channels: list[TicketsChannelRead]
    status_configs: list[TicketsStatusConfigRead]
    task_templates: list[TicketsTaskTemplateRead]
    evidence_classifications: list[TicketsEvidenceClassificationRead] = Field(default_factory=list)
    tickets: list[TicketsItemRead]
    tasks: list[TicketsBackofficeTaskRead]
    field_occurs: list[TicketsFieldOccurRead]
    persons: list[TicketsRefOption]
    depots: list[TicketsRefOption]
    materials: list[TicketsRefOption]
    pop_points: list[TicketsRefOption] = Field(default_factory=list)
    lpu_services: list[TicketsRefOption] = Field(default_factory=list)


class TicketsRdoAttachmentItem(BaseModel):
    id: str
    filename: str
    content_type: str | None = None
    file_size_bytes: int | None = None
    url: str | None = None
    source: str = "storage"
    caption: str | None = None
    sender_name: str | None = None
    occurred_at: datetime | None = None
    evidence_classification_name: str | None = None
    evidence_classification_color: str | None = None


class TicketsRdoMaterialItem(BaseModel):
    material_id: str | None = None
    code: str | None = None
    name: str
    quantity: float = 0.0
    serial_number: str | None = None
    notes: str | None = None
    occur_protocol: str | None = None
    applied_at: str | None = None


class TicketsRdoReportResponse(BaseModel):
    ticket: TicketsItemRead
    occurs: list[TicketsFieldOccurRead] = Field(default_factory=list)
    tasks: list[TicketsBackofficeTaskRead] = Field(default_factory=list)
    timeline: list[TicketsTimelineEventRead] = Field(default_factory=list)
    applied_services: list[TicketsAppliedServiceRead] = Field(default_factory=list)
    materials: list[TicketsRdoMaterialItem] = Field(default_factory=list)
    attachments: list[TicketsRdoAttachmentItem] = Field(default_factory=list)
    total_company_services: float = 0.0
    total_worker_services: float = 0.0
    is_public_view: bool = False
    generated_at: datetime


# =============================================================================
# POPs / Pontos de Presença / Equipamentos (Onda 1)
# =============================================================================
class TicketsPopBase(BaseModel):
    depot_id: uuid.UUID | None = None
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    region_id: int = 0
    is_active: bool = True
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopCreate(TicketsPopBase):
    pass


class TicketsPopUpdate(BaseModel):
    depot_id: uuid.UUID | None = None
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    region_id: int | None = None
    is_active: bool | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopRead(TicketsPopBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    depot_name: str | None = None
    points_count: int = 0
    equipments_count: int = 0
    created_at: datetime
    updated_at: datetime


class TicketsPopEquipmentTypeBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    is_active: bool = True
    legacy_id: int | None = None


class TicketsPopEquipmentTypeCreate(TicketsPopEquipmentTypeBase):
    pass


class TicketsPopEquipmentTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None
    legacy_id: int | None = None


class TicketsPopEquipmentTypeRead(TicketsPopEquipmentTypeBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    equipments_count: int = 0
    created_at: datetime
    updated_at: datetime


class TicketsPopPointBase(BaseModel):
    pop_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    owner_person_id: uuid.UUID | None = None
    contact_person_id: uuid.UUID | None = None
    code: int | None = None
    name: str = Field(..., min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=250)
    gps_lat: str | None = Field(default=None, max_length=32)
    gps_lng: str | None = Field(default=None, max_length=32)
    room: str | None = Field(default=None, max_length=40)
    floor: str | None = Field(default=None, max_length=80)
    address_number: str | None = Field(default=None, max_length=20)
    address_street: str | None = Field(default=None, max_length=150)
    district: str | None = Field(default=None, max_length=100)
    zip_code: str | None = Field(default=None, max_length=16)
    city: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=10)
    ibge_code: str | None = Field(default=None, max_length=20)
    owner_name: str | None = Field(default=None, max_length=100)
    backbone: str | None = Field(default=None, max_length=60)
    local_type: str | None = Field(default=None, max_length=60)
    rack_responsible: str | None = Field(default=None, max_length=60)
    keys_info: str | None = Field(default=None, max_length=60)
    has_dwdm: bool = False
    dwdm_tech: str | None = Field(default=None, max_length=60)
    is_monitored: bool = False
    rectifier_brand: str | None = Field(default=None, max_length=60)
    rectifier_quantity: int = 0
    rectifier_capacity: str | None = Field(default=None, max_length=32)
    battery_quantity: int = 0
    battery_capacity: str | None = Field(default=None, max_length=32)
    air_quantity: int = 0
    air_btus: int = 0
    contact_name: str | None = Field(default=None, max_length=80)
    contact_phone: str | None = Field(default=None, max_length=32)
    has_raman: bool = False
    is_combined: bool = False
    is_active: bool = True
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopPointCreate(TicketsPopPointBase):
    pass


class TicketsPopPointUpdate(BaseModel):
    pop_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    owner_person_id: uuid.UUID | None = None
    contact_person_id: uuid.UUID | None = None
    code: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=250)
    gps_lat: str | None = Field(default=None, max_length=32)
    gps_lng: str | None = Field(default=None, max_length=32)
    room: str | None = Field(default=None, max_length=40)
    floor: str | None = Field(default=None, max_length=80)
    address_number: str | None = Field(default=None, max_length=20)
    address_street: str | None = Field(default=None, max_length=150)
    district: str | None = Field(default=None, max_length=100)
    zip_code: str | None = Field(default=None, max_length=16)
    city: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=10)
    ibge_code: str | None = Field(default=None, max_length=20)
    owner_name: str | None = Field(default=None, max_length=100)
    backbone: str | None = Field(default=None, max_length=60)
    local_type: str | None = Field(default=None, max_length=60)
    rack_responsible: str | None = Field(default=None, max_length=60)
    keys_info: str | None = Field(default=None, max_length=60)
    has_dwdm: bool | None = None
    dwdm_tech: str | None = Field(default=None, max_length=60)
    is_monitored: bool | None = None
    rectifier_brand: str | None = Field(default=None, max_length=60)
    rectifier_quantity: int | None = None
    rectifier_capacity: str | None = Field(default=None, max_length=32)
    battery_quantity: int | None = None
    battery_capacity: str | None = Field(default=None, max_length=32)
    air_quantity: int | None = None
    air_btus: int | None = None
    contact_name: str | None = Field(default=None, max_length=80)
    contact_phone: str | None = Field(default=None, max_length=32)
    has_raman: bool | None = None
    is_combined: bool | None = None
    is_active: bool | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopPointRead(TicketsPopPointBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    pop_label: str | None = None
    requester_name: str | None = None
    owner_person_name: str | None = None
    contact_person_name: str | None = None
    equipments_count: int = 0
    created_at: datetime
    updated_at: datetime


class TicketsPopEquipmentBase(BaseModel):
    pop_point_id: uuid.UUID
    equipment_type_id: uuid.UUID | None = None
    host_name: str = Field(..., min_length=1, max_length=255)
    tech_id: int = 0
    is_active: bool = True
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopEquipmentCreate(TicketsPopEquipmentBase):
    pass


class TicketsPopEquipmentUpdate(BaseModel):
    pop_point_id: uuid.UUID | None = None
    equipment_type_id: uuid.UUID | None = None
    host_name: str | None = Field(default=None, min_length=1, max_length=255)
    tech_id: int | None = None
    is_active: bool | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class TicketsPopEquipmentRead(TicketsPopEquipmentBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    workspace_id: uuid.UUID
    pop_point_name: str | None = None
    equipment_type_name: str | None = None
    created_at: datetime
    updated_at: datetime


class TicketsPopsKpisSummary(BaseModel):
    pops_total: int = 0
    pop_points_total: int = 0
    equipment_types_total: int = 0
    equipments_total: int = 0
    dwdm_points_total: int = 0
    monitored_points_total: int = 0


class TicketsPopsBootstrapResponse(BaseModel):
    kpis: TicketsPopsKpisSummary = Field(default_factory=TicketsPopsKpisSummary)
    pops: list[TicketsPopRead]
    pop_points: list[TicketsPopPointRead]
    equipment_types: list[TicketsPopEquipmentTypeRead]
    equipments: list[TicketsPopEquipmentRead]
    persons: list[TicketsRefOption]
    depots: list[TicketsRefOption]
