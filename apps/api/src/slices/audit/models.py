import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base

# Registra a tabela `workspaces` no Registry do SQLAlchemy para que as FK em texto
# ("workspaces.id") de AuditLog/SystemIncident resolvam mesmo quando o worker importa
# a fatia `audit` isoladamente (sem a descoberta completa da API) — evita
# NoReferencedTableError no startup do arq. Padrão das fatias irmãs (themes/apikeys/
# storage/feature_flags).
from src.slices.workspaces.models import Workspace  # noqa: E402,F401


class AuditLog(Base):
    """Trilha de auditoria imutável de eventos operacionais e de compliance."""

    __tablename__ = "audit_logs"

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)


class SystemIncident(Base):
    """Registro de incidente técnico capturado pelo Flight Recorder (erros 500 ou requisições lentas >1s)."""

    __tablename__ = "system_incidents"
    # Índice de data para o expurgo diário de retenção (purge_expired_logs_task).
    __table_args__ = (Index("ix_system_incidents_created_at", "created_at"),)

    incident_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    incident_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)  # EXCEPTION_500 | SLOW_REQUEST
    status_code: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(500), index=True, nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    traceback: Mapped[str | None] = mapped_column(Text, nullable=True)
    flight_logs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ObserverReport(Base):
    """Relatório persistido de observação unificada (Produção + Dev + Guardrails) em /auditoria/observador."""

    __tablename__ = "observer_reports"

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    triggered_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trigger_source: Mapped[str] = mapped_column(
        String(40), default="manual_ui", nullable=False, index=True
    )  # manual_ui | cli_skill | auto_seed
    overall_status: Mapped[str] = mapped_column(
        String(32), default="healthy", nullable=False, index=True
    )  # healthy | warning | critical
    prod_status: Mapped[str] = mapped_column(String(32), default="healthy", nullable=False)
    prod_containers_healthy: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    prod_containers_total: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    prod_api_errors_24h: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    worker_j_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    worker_j_retried: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    worker_j_complete: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incidents_total_24h: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incidents_500_24h: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incidents_slow_24h: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    guardrails_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    guardrails_summary: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    summary_prod: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary_observe: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary_dev: Mapped[str] = mapped_column(Text, default="", nullable=False)
    priorities: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    snapshot_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
