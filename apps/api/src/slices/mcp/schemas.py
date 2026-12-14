"""Schemas Pydantic v2 da fatia Servidor MCP (Model Context Protocol)."""

import uuid
from typing import Any

from pydantic import BaseModel, Field, field_validator


class McpToolDescriptor(BaseModel):
    name: str
    slice_id: str
    slice_label: str
    category: str = "addon"
    description: str
    required_scope: str = "read"
    inputSchema: dict[str, Any] = Field(default_factory=dict)
    annotations: dict[str, Any] = Field(default_factory=dict)


class McpSliceCatalogEntry(BaseModel):
    slice_id: str
    slice_label: str
    category: str
    description: str
    tools_count: int
    tools: list[McpToolDescriptor]


class McpCatalogResponse(BaseModel):
    server_name: str
    server_version: str
    protocol_version: str
    endpoint_url: str
    workspace_id: uuid.UUID
    total_slices: int
    total_tools: int
    read_tools_count: int
    write_tools_count: int
    slices: list[McpSliceCatalogEntry]
    tools: list[McpToolDescriptor]


class McpToolExecuteRequest(BaseModel):
    tool_name: str = Field(..., min_length=1, max_length=120, description="Nome da tool MCP a executar")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Argumentos JSON da tool")


class McpToolExecuteResponse(BaseModel):
    tool_name: str
    slice_id: str
    required_scope: str
    is_error: bool = False
    duration_ms: float
    content: list[dict[str, Any]]
    parsed_json: Any | None = None
    structured_content: dict[str, Any] | None = None


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = None
    method: str
    params: dict[str, Any] | None = Field(default_factory=dict)

    @field_validator("params", mode="before")
    @classmethod
    def _coerce_null_params(cls, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        raise ValueError("Parâmetro 'params' deve ser um objeto JSON ou null.")
