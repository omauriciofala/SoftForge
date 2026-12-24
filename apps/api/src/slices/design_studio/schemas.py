"""Schemas Pydantic da fatia `design_studio` (Modo Design em ambiente dev — ADR-0024)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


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
