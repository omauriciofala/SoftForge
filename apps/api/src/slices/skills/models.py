"""Modelos SQLAlchemy 2.0 da fatia vertical Skills Hub (`skill_catalogs`, `agent_skills`, `agent_skill_files`, `skill_articles`)."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base
from src.slices.auth.models import User  # noqa: F401
from src.slices.workspaces.models import Workspace  # noqa: F401


class SkillCatalog(Base):
    """Catálogo / MCP Virtual que agrupa skills e expõe endpoint `/mcp/<slug>` isolado."""

    __tablename__ = "skill_catalogs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    catalog_items: Mapped[list["SkillCatalogItem"]] = relationship(
        "SkillCatalogItem",
        back_populates="catalog",
        cascade="all, delete-orphan",
    )


class AgentSkill(Base):
    """Skill reutilizável de agente (`SKILL.md` + metadados + vetor para busca semântica)."""

    __tablename__ = "agent_skills"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_agent_skills_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    skill_md: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    version: Mapped[str] = mapped_column(String(40), default="1.0.0", nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    files: Mapped[list["AgentSkillFile"]] = relationship(
        "AgentSkillFile",
        back_populates="skill",
        cascade="all, delete-orphan",
        order_by="AgentSkillFile.path",
    )
    catalog_links: Mapped[list["SkillCatalogItem"]] = relationship(
        "SkillCatalogItem",
        back_populates="skill",
        cascade="all, delete-orphan",
    )


class AgentSkillFile(Base):
    """Arquivo auxiliar pertencente a uma skill (`references/`, `scripts/`, `examples/`, `resources/`)."""

    __tablename__ = "agent_skill_files"
    __table_args__ = (
        UniqueConstraint("skill_id", "path", name="uq_agent_skill_files_skill_path"),
    )

    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), default="text/markdown", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_b64: Mapped[str | None] = mapped_column(Text, nullable=True)

    skill: Mapped[AgentSkill] = relationship("AgentSkill", back_populates="files")


class SkillCatalogItem(Base):
    """Vínculo N:N entre um MCP Virtual (`SkillCatalog`) e uma skill (`AgentSkill`)."""

    __tablename__ = "skill_catalog_items"
    __table_args__ = (
        UniqueConstraint("catalog_id", "skill_id", name="uq_skill_catalog_items_pair"),
    )

    catalog_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skill_catalogs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_resource: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    as_prompt: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    catalog: Mapped[SkillCatalog] = relationship("SkillCatalog", back_populates="catalog_items")
    skill: Mapped[AgentSkill] = relationship("AgentSkill", back_populates="catalog_links")


class SkillArticle(Base):
    """Artigo ou guia de documentação publicado no Blog da Vitrine Pública de Skills."""

    __tablename__ = "skill_articles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_skill_articles_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content_md: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
