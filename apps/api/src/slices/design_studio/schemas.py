"""Schemas Pydantic da fatia `design_studio` (Modo Design em ambiente dev — ADR-0024)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DesignMutationItem(BaseModel):
    loc: str = Field(..., min_length=5, max_length=320, description="Coordenada relPath:line:col")
    kind: Literal["text", "prop", "grid_span"] = Field(..., description="Tipo de mutação AST")
    propName: str | None = Field(default=None, max_length=64)
    expectedOriginal: str | None = Field(default=None, max_length=2000)
    newValue: Any = None


class DesignBatchRequest(BaseModel):
    mutations: list[DesignMutationItem] = Field(..., min_length=1, max_length=100)
    summary: str | None = Field(default=None, max_length=120)


class DesignStatusResponse(BaseModel):
    enabled: bool
    bridge_online: bool
    head_sha: str | None = None
    head_subject: str | None = None
    can_revert: bool = False
    error: str | None = None


class DesignPreviewResponse(BaseModel):
    ok: bool
    diff: str = ""
    touched_files: list[str] = Field(default_factory=list)
    applied_count: int = 0


class DesignApplyResponse(BaseModel):
    ok: bool
    commit_sha: str | None = None
    commit_subject: str | None = None
    touched_files: list[str] = Field(default_factory=list)
    diff: str = ""
    pushed: bool = False
    push_warning: str = ""
    can_revert: bool = False


class DesignRevertResponse(BaseModel):
    ok: bool
    reverted_sha: str | None = None
    commit_sha: str | None = None
    commit_subject: str | None = None
    pushed: bool = False
    can_revert: bool = False


class DesignCodemodSwapItem(BaseModel):
    loc: str = Field(..., min_length=5, max_length=320)
    targetComponent: Literal["Button", "Input", "ClearableInput", "SearchableSelect"]


class DesignCodemodSwapRequest(BaseModel):
    items: list[DesignCodemodSwapItem] = Field(..., min_length=1, max_length=100)
    dry_run: bool = False
    summary: str | None = Field(default=None, max_length=120)


class DesignCodemodSwapResponse(BaseModel):
    ok: bool
    dry_run: bool = False
    diff: str = ""
    touched_files: list[str] = Field(default_factory=list)
    swapped_count: int = 0
    commit_sha: str | None = None
    commit_subject: str | None = None
    can_revert: bool = False


class DesignRegistryPresetRequest(BaseModel):
    kind: Literal["preset", "composite_block"] = "preset"
    component_name: str | None = Field(default=None, max_length=80)
    name: str = Field(..., min_length=2, max_length=80)
    category: str | None = Field(default="formularios", max_length=40)
    description: str | None = Field(default="", max_length=200)
    props: dict[str, Any] = Field(default_factory=dict)
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class DesignRegistryPresetResponse(BaseModel):
    ok: bool
    kind: str
    slug: str
    commit_sha: str | None = None
    commit_subject: str | None = None


class DesignComponentSourceResponse(BaseModel):
    ok: bool
    file: str
    content: str
    sha256: str


class DesignComponentSourceUpdateRequest(BaseModel):
    file: str = Field(..., min_length=10, max_length=180)
    content: str = Field(..., min_length=10, max_length=200000)
    summary: str | None = Field(default=None, max_length=120)


class DesignComponentSourceUpdateResponse(BaseModel):
    ok: bool
    file: str
    sha256: str
    version: str | None = None
    commit_sha: str | None = None
    commit_subject: str | None = None


class DesignBlueprintCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    design_system: str = Field(default="sf-design", max_length=40)
    target_feature: str | None = Field(default=None, max_length=80)
    layout_json: list[dict[str, Any]] = Field(default_factory=list)
    generated_tsx: str = Field(default="")


class DesignBlueprintUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    design_system: str | None = Field(default=None, max_length=40)
    target_feature: str | None = Field(default=None, max_length=80)
    layout_json: list[dict[str, Any]] | None = None
    generated_tsx: str | None = None


class DesignBlueprintResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    sequence_number: int
    code: str
    name: str
    design_system: str
    target_feature: str | None = None
    layout_json: list[dict[str, Any]] = Field(default_factory=list)
    generated_tsx: str = ""
    created_by_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class DesignBlockCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=80)
    name: str = Field(..., min_length=2, max_length=140)
    category: str = Field(default="composicao", max_length=40)
    design_system: str = Field(default="sf-design", max_length=40)
    description: str | None = Field(default=None, max_length=240)
    nodes_json: list[dict[str, Any]] = Field(default_factory=list)


class DesignBlockResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    category: str
    design_system: str
    description: str | None = None
    nodes_json: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DesignMaterializeBlueprintRequest(BaseModel):
    blueprint_code: str = Field(default="BP-0001", max_length=24)
    feature_slug: str = Field(..., min_length=2, max_length=48)
    component_name: str = Field(..., min_length=2, max_length=64)
    tsx_content: str = Field(..., min_length=20, max_length=200000)


class DesignMaterializeBlueprintResponse(BaseModel):
    ok: bool
    file: str
    commit_sha: str | None = None
    commit_subject: str | None = None
