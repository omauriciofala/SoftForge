import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base

# Garante resolução das FKs quando `profile` for carregado em isolamento
from src.slices.auth.models import User  # noqa: F401
from src.slices.storage.models import StoredFile  # noqa: F401
from src.slices.workspaces.models import Workspace  # noqa: F401


class ProfileFeedPost(Base):
    """Publicação pessoal no Meu Feed de usuário dentro de um Workspace."""

    __tablename__ = "profile_feed_posts"
    __table_args__ = (
        Index(
            "ix_profile_feed_posts_ws_author_created",
            "workspace_id",
            "author_user_id",
            "created_at",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    author_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(20),
        default="workspace",
        nullable=False,
    )  # workspace | private

    author: Mapped["User"] = relationship("User", lazy="joined")
    attachments: Mapped[list["ProfileFeedAttachment"]] = relationship(
        "ProfileFeedAttachment",
        back_populates="post",
        cascade="all, delete-orphan",
        order_by="ProfileFeedAttachment.sort_order",
    )
    likes: Mapped[list["ProfileFeedLike"]] = relationship(
        "ProfileFeedLike",
        back_populates="post",
        cascade="all, delete-orphan",
    )
    comments: Mapped[list["ProfileFeedComment"]] = relationship(
        "ProfileFeedComment",
        back_populates="post",
        cascade="all, delete-orphan",
        order_by="ProfileFeedComment.created_at",
    )


class ProfileFeedAttachment(Base):
    """Imagem ou anexo vinculado a uma publicação do Meu Feed (armazenado no Storage)."""

    __tablename__ = "profile_feed_attachments"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profile_feed_posts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    storage_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    post: Mapped["ProfileFeedPost"] = relationship("ProfileFeedPost", back_populates="attachments")


class ProfileFeedLike(Base):
    """Curtida única de um usuário em uma publicação do Meu Feed."""

    __tablename__ = "profile_feed_likes"
    __table_args__ = (
        UniqueConstraint("post_id", "user_id", name="uq_profile_feed_like_post_user"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profile_feed_posts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    post: Mapped["ProfileFeedPost"] = relationship("ProfileFeedPost", back_populates="likes")


class ProfileFeedComment(Base):
    """Comentário em uma publicação do Meu Feed."""

    __tablename__ = "profile_feed_comments"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profile_feed_posts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    author_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)

    post: Mapped["ProfileFeedPost"] = relationship("ProfileFeedPost", back_populates="comments")
    author: Mapped["User"] = relationship("User", lazy="joined")
