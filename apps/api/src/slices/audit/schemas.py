import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AuditLogResponse(BaseModel):
    """Representação de um registro imutável de auditoria."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Identificador único do evento de auditoria")
    workspace_id: uuid.UUID | None = Field(None, description="Workspace associado à ação, se aplicável")
    user_id: uuid.UUID | None = Field(None, description="Usuário que executou a ação")
    user_email: str | None = Field(None, description="E-mail do autor no momento da ação")
    action: str = Field(..., description="Nome da ação realizada (ex: auth.login, project.created)")
    resource_type: str = Field(..., description="Tipo do recurso afetado (ex: project, user, workspace)")
    resource_id: str | None = Field(None, description="ID do recurso afetado")
    ip_address: str | None = Field(None, description="Endereço IP de origem")
    user_agent: str | None = Field(None, description="User-Agent do cliente HTTP")
    created_at: datetime = Field(..., description="Data e hora do registro em UTC")


class AuditLogListResponse(BaseModel):
    """Lista paginada de registros de auditoria."""

    items: list[AuditLogResponse] = Field(..., description="Lista de eventos de auditoria")
    total: int = Field(..., description="Total de eventos correspondentes aos filtros")
    page: int = Field(..., description="Página atual (base 1)")
    page_size: int = Field(..., description="Quantidade de itens por página")


class SystemIncidentResponse(BaseModel):
    """Representação de um incidente técnico capturado pelo Flight Recorder."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Identificador único no banco")
    incident_id: str = Field(..., description="Identificador amigável do incidente (ex: INC-XXXX)")
    request_id: str | None = Field(None, description="Request ID de correlação")
    incident_type: str = Field(..., description="Tipo do incidente (EXCEPTION_500, SLOW_REQUEST)")
    status_code: int = Field(..., description="Código de status HTTP")
    duration_ms: float = Field(..., description="Duração total da requisição em milissegundos")
    method: str = Field(..., description="Método HTTP da requisição")
    path: str = Field(..., description="Caminho/Rota da requisição")
    error_type: str | None = Field(None, description="Tipo da exceção Python, se houver")
    error_message: str | None = Field(None, description="Mensagem de erro sanitizada")
    traceback: str | None = Field(None, description="Stack trace sanitizado")
    flight_logs: list[dict[str, Any]] = Field(default_factory=list, description="Histórico de logs em memória da requisição")
    workspace_id: uuid.UUID | None = Field(None, description="Workspace afetado")
    user_id: uuid.UUID | None = Field(None, description="Usuário logado")
    user_email: str | None = Field(None, description="E-mail do usuário")
    ip_address: str | None = Field(None, description="Endereço IP")
    user_agent: str | None = Field(None, description="User-Agent")
    created_at: datetime = Field(..., description="Data e hora do registro em UTC")


class SystemIncidentListResponse(BaseModel):
    """Lista paginada de incidentes técnicos."""

    items: list[SystemIncidentResponse] = Field(..., description="Lista de incidentes")
    total: int = Field(..., description="Total de incidentes encontrados")
    page: int = Field(..., description="Página atual")
    page_size: int = Field(..., description="Tamanho da página")
