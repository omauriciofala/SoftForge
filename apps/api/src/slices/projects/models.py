import enum
import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class ProjectKind(enum.StrEnum):
    PRODUCT = "product"
    PROJECT = "project"
    INFRA = "infra"
    LIBRARY = "library"


class ProjectStatus(enum.StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    MAINTENANCE = "maintenance"
    ARCHIVED = "archived"


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_projects_workspace_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(
        String(32),
        default=ProjectKind.PROJECT.value,
        server_default=ProjectKind.PROJECT.value,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default=ProjectStatus.ACTIVE.value,
        server_default=ProjectStatus.ACTIVE.value,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    dev_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    prod_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    execution_host: Mapped[str | None] = mapped_column(String(64), nullable=True)
    git_repo_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stack: Mapped[str | None] = mapped_column(String(160), nullable=True)
    obsidian_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
