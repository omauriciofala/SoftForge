import enum
import re
import secrets
import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.config import settings
from src.core.database import Base

TASK_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
TASK_CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3}$")


def generate_random_task_code() -> str:
    """Gera um código alfanumérico único XXX-XXX sem caracteres ambíguos (0/O/1/I)."""
    left = "".join(secrets.choice(TASK_CODE_ALPHABET) for _ in range(3))
    right = "".join(secrets.choice(TASK_CODE_ALPHABET) for _ in range(3))
    return f"{left}-{right}"


def normalize_task_code(raw: str | None) -> str | None:
    """Normaliza referências como 'k7m-9p2', '#K7M-9P2' ou 'k7m9p2' para 'K7M-9P2'."""
    if not raw:
        return None
    cleaned = raw.strip().lstrip("#").strip().upper()
    if TASK_CODE_RE.match(cleaned):
        return cleaned
    compact = re.sub(r"[\s-]+", "", cleaned)
    if len(compact) == 6 and all(ch in TASK_CODE_ALPHABET for ch in compact):
        if "-" in cleaned or not compact.isdigit():
            return f"{compact[:3]}-{compact[3:]}"
    return None


class DevTaskStatus(enum.StrEnum):
    DRAFT = "draft"
    NEW = "new"
    INTERVIEW = "interview"
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


_STATUS_ALIASES: dict[str, str] = {
    "aberta": DevTaskStatus.NEW.value,
    "abertas": DevTaskStatus.NEW.value,
    "nova": DevTaskStatus.NEW.value,
    "new": DevTaskStatus.NEW.value,
    "rascunho": DevTaskStatus.DRAFT.value,
    "draft": DevTaskStatus.DRAFT.value,
    "todo": DevTaskStatus.PLANNED.value,
    "homologation": DevTaskStatus.REVIEW.value,
    "homologacao": DevTaskStatus.REVIEW.value,
}


def normalize_dev_task_status(raw: str | None) -> str | None:
    """Normaliza aliases retroativos ('aberta'/'abertas'/'nova' -> 'new', 'rascunho' -> 'draft', 'todo' -> 'planned', 'homologation' -> 'review')."""
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    mapped = _STATUS_ALIASES.get(cleaned, cleaned)
    valid = {s.value for s in DevTaskStatus}
    if mapped not in valid:
        raise ValueError(f"Status inválido para tarefa de desenvolvimento: '{raw}'")
    return mapped


class DevTaskType(enum.StrEnum):
    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    TEST = "test"
    DOC = "doc"
    CHORE = "chore"


class DevTaskPriority(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class DevTaskExecutionMode(enum.StrEnum):
    FULL = "full"
    EXPRESS = "express"


class DevTaskNoteType(enum.StrEnum):
    PROGRESS = "progress"
    DECISION = "decision"
    BLOCKER = "blocker"
    VERIFICATION = "verification"
    HOMOLOGATION = "homologation"


# Estados da fila remota. Os nomes são próprios para o despacho automático local nunca os escolher.
REMOTE_QUEUED = "remote_queued"
REMOTE_RUNNING = "remote_running"
REMOTE_CANCELLING = "remote_cancelling"
REMOTE_ACTIVE_STATUSES = frozenset({REMOTE_QUEUED, REMOTE_RUNNING, REMOTE_CANCELLING})


class DevTask(Base):
    __tablename__ = "dev_tasks"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_dev_tasks_workspace_code"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    assistant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    parent_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_tasks.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    task_number: Mapped[int] = mapped_column(
        Integer,
        default=1,
        index=True,
        nullable=False,
    )
    code: Mapped[str] = mapped_column(
        String(16),
        default=generate_random_task_code,
        index=True,
        nullable=False,
    )
    terminal_session_id: Mapped[str | None] = mapped_column(
        String(64),
        index=True,
        nullable=True,
    )
    agent_conversation_id: Mapped[str | None] = mapped_column(
        String(128),
        index=True,
        nullable=True,
    )
    agent_profile: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    slice_name: Mapped[str] = mapped_column(
        String(100),
        default="core",
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    interview_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    self_evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    delivery_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    dev_commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prod_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    domain_target: Mapped[str] = mapped_column(
        String(120),
        default=lambda: settings.default_domain,
        nullable=False,
    )
    task_type: Mapped[str] = mapped_column(String(50), default=DevTaskType.FEATURE.value, nullable=False)
    priority: Mapped[str] = mapped_column(String(50), default=DevTaskPriority.MEDIUM.value, nullable=False)
    execution_mode: Mapped[str] = mapped_column(
        String(16),
        default=DevTaskExecutionMode.FULL.value,
        server_default=DevTaskExecutionMode.FULL.value,
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(50), default=DevTaskStatus.DRAFT.value, index=True, nullable=False)

    @property
    def instruction(self) -> str | None:
        return self.description

    @instruction.setter
    def instruction(self, val: str | None) -> None:
        self.description = val

    @property
    def formatted_number(self) -> str:
        return self.code or f"#{self.task_number:03d}"

    @property
    def project_name(self) -> str | None:
        val = getattr(self, "_project_name", None)
        return str(val) if val else None

    @property
    def project_slug(self) -> str | None:
        val = getattr(self, "_project_slug", None)
        return str(val) if val else None

    @property
    def project_dev_path(self) -> str | None:
        val = getattr(self, "_project_dev_path", None)
        return str(val) if val else None

    @property
    def project_kind(self) -> str | None:
        val = getattr(self, "_project_kind", None)
        return str(val) if val else None

    @property
    def project_prod_path(self) -> str | None:
        val = getattr(self, "_project_prod_path", None)
        return str(val) if val else None

    @property
    def project_obsidian_path(self) -> str | None:
        val = getattr(self, "_project_obsidian_path", None)
        return str(val) if val else None

    @property
    def project_execution_host(self) -> str | None:
        val = getattr(self, "_project_execution_host", None)
        return str(val) if val else None

    @property
    def remote_state(self) -> str | None:
        """Situação na fila remota; fica vazia assim que a tarefa sai da etapa correspondente."""
        if self.status == DevTaskStatus.PLANNED.value and self.dispatch_status == REMOTE_QUEUED:
            return "queued"
        if self.status == DevTaskStatus.IN_PROGRESS.value:
            return {REMOTE_RUNNING: "running", REMOTE_CANCELLING: "cancelling"}.get(self.dispatch_status or "")
        return None

    @property
    def executor_online(self) -> bool | None:
        val = getattr(self, "_executor_online", None)
        return bool(val) if val is not None else None

    @property
    def assistant_name(self) -> str | None:
        val = getattr(self, "_assistant_name", None)
        return str(val) if val else None

    @property
    def solicitation_codes(self) -> list[str]:
        cached = getattr(self, "_solicitation_codes", None)
        if isinstance(cached, list):
            return list(cached)
        return []

    @property
    def verification_status(self) -> str | None:
        if self.status in (DevTaskStatus.REVIEW.value, DevTaskStatus.COMPLETED.value):
            if self.verification_output is not None or self.verification_command:
                return "passed"
        if self.status in (DevTaskStatus.FAILED.value, DevTaskStatus.BLOCKED.value):
            if self.verification_output:
                return "failed"
        if self.verification_command and self.verification_command.strip():
            return "pending"
        return None

    @property
    def subtasks_total(self) -> int:
        cached = getattr(self, "_subtasks_total", None)
        if isinstance(cached, int):
            return cached
        subs = getattr(self, "subtasks", None)
        return len(subs) if subs else 0

    @property
    def subtasks_completed(self) -> int:
        cached = getattr(self, "_subtasks_completed", None)
        if isinstance(cached, int):
            return cached
        subs = getattr(self, "subtasks", None)
        if not subs:
            return 0
        return sum(1 for item in subs if item.status == DevTaskStatus.COMPLETED.value)

    target_files: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    acceptance_criteria: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    verification_command: Mapped[str | None] = mapped_column(String(500), nullable=True)
    verification_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    git_branch: Mapped[str | None] = mapped_column(String(100), nullable=True)
    assigned_agent: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    auto_execute: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=sa.false(),
        nullable=False,
    )
    auto_execute_timeout_minutes: Mapped[int] = mapped_column(
        Integer,
        default=30,
        server_default="30",
        nullable=False,
    )
    dispatch_status: Mapped[str | None] = mapped_column(
        String(32),
        index=True,
        nullable=True,
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    dispatch_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_by_actor: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
    )
    dispatched_by_actor: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
    )
    execution_host: Mapped[str | None] = mapped_column(String(64), nullable=True)
    execution_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True, nullable=True)
    execution_prompt_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_timeout_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    executor_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    subtasks: Mapped[list["DevTask"]] = relationship(
        "DevTask",
        foreign_keys=[parent_task_id],
        cascade="all, delete-orphan",
        lazy="noload",
        order_by="DevTask.task_number.asc(), DevTask.created_at.asc()",
    )

    notes: Mapped[list["DevTaskNote"]] = relationship(
        "DevTaskNote",
        back_populates="task",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="DevTaskNote.created_at.asc()",
    )


class DevTaskNote(Base):
    __tablename__ = "dev_task_notes"

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_tasks.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    author: Mapped[str] = mapped_column(String(100), nullable=False)
    note_type: Mapped[str] = mapped_column(String(50), default=DevTaskNoteType.PROGRESS.value, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    task: Mapped["DevTask"] = relationship("DevTask", back_populates="notes")


DEV_TASK_WA_DEFAULT_EVENTS: tuple[str, ...] = (
    "planned",
    "review",
    "blocked",
    "failed",
    "interview_question",
)
DEV_TASK_WA_ALL_EVENTS: tuple[str, ...] = (
    "created",
    "interview",
    "interview_question",
    "planned",
    "in_progress",
    "review",
    "completed",
    "blocked",
    "failed",
    "promoted",
    "note",
)


class DevTaskWhatsAppGroup(Base):
    """Grupo WhatsApp (@g.us) configurado para notificações e interação agêntica com Tarefas de IA."""

    __tablename__ = "dev_task_whatsapp_groups"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "instance_id",
            "group_jid",
            name="uq_dev_task_wa_groups_ws_inst_jid",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    group_jid: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    group_name: Mapped[str] = mapped_column(String(160), nullable=False)
    assistant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=sa.true(),
        index=True,
        nullable=False,
    )
    notify_events: Mapped[list[str]] = mapped_column(
        JSON,
        default=lambda: list(DEV_TASK_WA_DEFAULT_EVENTS),
        nullable=False,
    )
    allowed_sender_phones: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    memory_window_size: Mapped[int] = mapped_column(
        Integer,
        default=12,
        server_default="12",
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )


class DevTaskWhatsAppMessageLink(Base):
    """Vínculo entre mensagens WhatsApp (outbound/inbound), tarefas DevTask e confirmações pendentes."""

    __tablename__ = "dev_task_whatsapp_message_links"
    __table_args__ = (
        sa.Index("ix_dev_task_wa_links_group_ext", "group_id", "external_message_id"),
        sa.Index("ix_dev_task_wa_links_group_sender", "group_id", "sender_key"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_task_whatsapp_groups.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    external_message_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    direction: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_tasks.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    task_code: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    sender_key: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    pending_confirmation_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class DevTaskExecutor(Base):
    """Último contato de cada servidor de execução com a fila remota do workspace."""

    __tablename__ = "dev_task_executors"
    __table_args__ = (
        UniqueConstraint("workspace_id", "host", name="uq_dev_task_executors_workspace_host"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    host: Mapped[str] = mapped_column(String(64), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# Re-exporta modelos de Solicitações para autodiscovery via Base.metadata
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DEFAULT_SOLICITATION_LABELS as DEFAULT_SOLICITATION_LABELS,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitation as DevSolicitation,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationAuthorType as DevSolicitationAuthorType,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationLabel as DevSolicitationLabel,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationLabelLink as DevSolicitationLabelLink,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationMessage as DevSolicitationMessage,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationStatus as DevSolicitationStatus,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    DevSolicitationTaskLink as DevSolicitationTaskLink,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    format_solicitation_code as format_solicitation_code,
)
from src.slices.dev_tasks.solicitations_models import (  # noqa: E402, F401
    normalize_solicitation_code as normalize_solicitation_code,
)
