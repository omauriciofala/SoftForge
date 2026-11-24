"""Modelos SQLAlchemy da fatia Terminal PTY (configuração de agentes por Workspace)."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base

# Garante resolução das FKs quando `terminal` for carregado em isolamento
from src.slices.auth.models import User  # noqa: F401
from src.slices.workspaces.models import Workspace  # noqa: F401


class TerminalAgentSetting(Base):
    """Habilitação por Workspace de agentes no drawer TUI global Terminal de Agentes."""

    __tablename__ = "terminal_agent_settings"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "agent_profile",
            name="uq_terminal_agent_settings_ws_profile",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_profile: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
