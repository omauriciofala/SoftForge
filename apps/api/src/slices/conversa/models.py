import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base
from src.core.slugs import generate_fallback_slug


class ConversaChannelConnection(Base):
    """Credenciais e conexões multicanal do App Conversa (WhatsApp Gateway, WhatsApp Cloud, IG, Messenger, GBP)."""

    __tablename__ = "conversa_channel_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel_type: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # whatsapp | whatsapp_cloud | instagram | messenger | gbp
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    external_account_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    encrypted_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_last4: Mapped[str | None] = mapped_column(String(12), nullable=True)
    webhook_verify_token: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="connected",
        index=True,
        nullable=False,
    )  # connected | disconnected | error
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class ConversaTemplate(Base):
    """Modelos de mensagem HSM aprovados para disparo fora da janela de 24h."""

    __tablename__ = "conversa_templates"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="pt_BR", nullable=False)
    category: Mapped[str] = mapped_column(
        String(30),
        default="UTILITY",
        nullable=False,
    )  # UTILITY | MARKETING | AUTHENTICATION
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    header_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    footer_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    variables_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="APPROVED",
        index=True,
        nullable=False,
    )  # APPROVED | PENDING | REJECTED
    meta_template_id: Mapped[str | None] = mapped_column(String(100), nullable=True)


class ConversaFavoriteFolder(Base):
    """Pasta de Favoritos compartilhada por workspace e tipada (`group` | `contact`) na sidebar do CRM."""

    __tablename__ = "conversa_favorite_folders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_conversa_fav_folder_ws_name"),
        UniqueConstraint("workspace_id", "slug", name="uq_conversa_fav_folders_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(140),
        nullable=False,
        index=True,
        default=lambda: generate_fallback_slug("pasta", max_length=140),
    )
    target_type: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
    )  # group | contact
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )



class ConversaContact(Base):
    """Contato omnichannel unificado do App Conversa com identidade estável `wa_identity` e ficha JSONB."""

    __tablename__ = "conversa_contacts"
    __allow_unmapped__ = True
    __table_args__ = (
        UniqueConstraint("workspace_id", "wa_identity", name="uq_conversa_contact_ws_identity"),
        UniqueConstraint("workspace_id", "slug", name="uq_conversa_contacts_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(
        String(30),
        default="whatsapp",
        index=True,
        nullable=False,
    )  # whatsapp | whatsapp_cloud | instagram | messenger | gbp
    wa_identity: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    canonical_phone: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    wa_user_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(180),
        nullable=False,
        index=True,
        default=lambda: generate_fallback_slug("contato", max_length=180),
    )
    name_source: Mapped[str] = mapped_column(
        String(20),
        default="perfil",
        nullable=False,
    )  # perfil | manual
    source: Mapped[str] = mapped_column(
        String(30),
        default="organico",
        index=True,
        nullable=False,
    )  # anuncio | organico | referido | conhecido | otro
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ficha: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    google_contact_resource_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    organization_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    favorite_folder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_favorite_folders.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # Atributos transitórios preenchidos em lote pelo service para serialização O(1)
    person_name: str | None = None
    person_profile_name: str | None = None
    person_code: int | None = None
    person_doc_num: str | None = None
    organization_person_name: str | None = None
    organization_person_code: int | None = None
    organization_person_doc_num: str | None = None
    favorite_folder_name: str | None = None
    favorite_folder_slug: str | None = None

    threads: Mapped[list["ConversaThread"]] = relationship(
        "ConversaThread",
        back_populates="contact",
        cascade="all, delete-orphan",
    )


class ConversaThread(Base):
    """Conversa 1:1 na Caixa de Entrada do App Conversa com controle de janela de 24h e pausa de IA."""

    __tablename__ = "conversa_threads"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_conversa_threads_ws_code"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str | None] = mapped_column(
        String(24),
        index=True,
        nullable=True,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(
        String(30),
        default="whatsapp",
        index=True,
        nullable=False,
    )  # whatsapp | whatsapp_cloud | instagram | messenger
    status: Mapped[str] = mapped_column(
        String(30),
        default="open",
        index=True,
        nullable=False,
    )  # open | resolved | closed | snoozed
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        index=True,
        nullable=False,
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )
    ai_paused: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_preview: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )
    last_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    contact: Mapped[ConversaContact] = relationship(
        "ConversaContact",
        back_populates="threads",
        lazy="selectin",
    )
    messages: Mapped[list["ConversaThreadMessage"]] = relationship(
        "ConversaThreadMessage",
        back_populates="thread",
        cascade="all, delete-orphan",
    )


class ConversaThreadMessage(Base):
    """Mensagem individual dentro de uma conversa 1:1 da Caixa de Entrada do App Conversa."""

    __tablename__ = "conversa_thread_messages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_conversa_thread_messages_ws_code"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_threads.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str | None] = mapped_column(
        String(24),
        index=True,
        nullable=True,
    )
    direction: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
    )  # inbound | outbound
    sender_type: Mapped[str] = mapped_column(
        String(20),
        default="operator",
        nullable=False,
    )  # contact | operator | ai | system
    sender_name: Mapped[str | None] = mapped_column(String(140), nullable=True)
    message_type: Mapped[str] = mapped_column(
        String(30),
        default="text",
        nullable=False,
    )  # text | template | image | audio | video | document
    body: Mapped[str] = mapped_column(Text, nullable=False)
    template_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    media_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    quoted_message_id: Mapped[str | None] = mapped_column(String(140), nullable=True)
    quoted_sender_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(140), index=True, nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="sent",
        nullable=False,
    )  # pending | sent | delivered | read | played | failed
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    played_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    transcription_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcription_status: Mapped[str] = mapped_column(
        String(20),
        default="none",
        server_default="none",
        nullable=False,
    )  # none | processing | completed | failed
    transcription_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    transcription_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    transcription_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reactions_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        server_default="{}",
        nullable=False,
    )

    thread: Mapped[ConversaThread] = relationship(
        "ConversaThread",
        back_populates="messages",
    )


class ConversaWhatsAppGroup(Base):
    """Grupo de WhatsApp monitorado via SoftForge WhatsApp Gateway no App Conversa."""

    __tablename__ = "conversa_whatsapp_groups"
    __allow_unmapped__ = True
    __table_args__ = (
        UniqueConstraint("workspace_id", "group_jid", name="uq_conversa_group_ws_jid"),
        UniqueConstraint("workspace_id", "slug", name="uq_conversa_wa_groups_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    group_jid: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    instance_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(180),
        nullable=False,
        index=True,
        default=lambda: generate_fallback_slug("grupo", max_length=180),
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    participant_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_monitored: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    is_announce: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    me_is_admin: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    is_participant: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_preview: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    favorite_folder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_favorite_folders.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # Atributos transitórios preenchidos em lote pelo service para serialização O(1)
    last_message_direction: str | None = None
    last_message_status: str | None = None
    favorite_folder_name: str | None = None
    favorite_folder_slug: str | None = None

    @property
    def can_send_messages(self) -> bool:
        if not self.is_participant:
            return False
        if self.is_announce and not self.me_is_admin:
            return False
        return True

    @property
    def send_restriction_reason(self) -> str | None:
        if not self.is_participant:
            return "not_participant"
        if self.is_announce and not self.me_is_admin:
            return "admins_only"
        return None

    messages: Mapped[list["ConversaWhatsAppGroupMessage"]] = relationship(
        "ConversaWhatsAppGroupMessage",
        back_populates="group",
        cascade="all, delete-orphan",
    )


class ConversaWhatsAppGroupMessage(Base):
    """Mensagem capturada ou enviada em um grupo de WhatsApp no App Conversa."""

    __tablename__ = "conversa_whatsapp_group_messages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_conversa_group_messages_ws_code"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_whatsapp_groups.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str | None] = mapped_column(
        String(24),
        index=True,
        nullable=True,
    )
    sender_jid: Mapped[str] = mapped_column(String(140), nullable=False)
    sender_name: Mapped[str] = mapped_column(String(160), nullable=False)
    sender_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), default="inbound", nullable=False)
    message_type: Mapped[str] = mapped_column(String(30), default="text", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quoted_message_id: Mapped[str | None] = mapped_column(String(140), nullable=True)
    quoted_participant: Mapped[str | None] = mapped_column(String(140), nullable=True)
    quoted_sender_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(140), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="sent",
        server_default="sent",
        nullable=False,
    )  # pending | sent | delivered | read | played | failed
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    played_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    receipts_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        server_default="{}",
        nullable=False,
    )
    transcription_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcription_status: Mapped[str] = mapped_column(
        String(20),
        default="none",
        server_default="none",
        nullable=False,
    )  # none | processing | completed | failed
    transcription_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    transcription_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    transcription_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reactions_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        server_default="{}",
        nullable=False,
    )

    group: Mapped[ConversaWhatsAppGroup] = relationship(
        "ConversaWhatsAppGroup",
        back_populates="messages",
    )


class ConversaSocialPost(Base):
    """Publicação orgânica/paga do Instagram ou Facebook monitorada no App Conversa."""

    __tablename__ = "conversa_social_posts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(
        String(30),
        default="instagram",
        index=True,
        nullable=False,
    )  # instagram | facebook
    external_post_id: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    permalink: Mapped[str | None] = mapped_column(String(500), nullable=True)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    likes_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    interactions: Mapped[list["ConversaSocialInteraction"]] = relationship(
        "ConversaSocialInteraction",
        back_populates="post",
        cascade="all, delete-orphan",
    )


class ConversaSocialInteraction(Base):
    """Comentário de post (Instagram/Facebook) ou Avaliação 1-5 estrelas (Google Meu Negócio)."""

    __tablename__ = "conversa_social_interactions"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_social_posts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    platform: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # instagram | facebook | gbp
    interaction_type: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # comment | review
    external_id: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    author_name: Mapped[str] = mapped_column(String(160), nullable=False)
    author_handle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1 a 5 (para GBP reviews)
    sentiment: Mapped[str] = mapped_column(
        String(20),
        default="neutral",
        nullable=False,
    )  # positive | neutral | negative
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | replied | archived
    reply_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_by: Mapped[str | None] = mapped_column(String(140), nullable=True)

    post: Mapped[ConversaSocialPost | None] = relationship(
        "ConversaSocialPost",
        back_populates="interactions",
        lazy="selectin",
    )


# =========================================================================
# 7. Pipeline Kanban (`conversa_pipeline`) — Fase 3
# =========================================================================


class ConversaLead(Base):
    """Card de Lead no Pipeline Kanban do App Conversa CRM."""

    __tablename__ = "conversa_leads"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    stage: Mapped[str] = mapped_column(
        String(40),
        default="novo",
        index=True,
        nullable=False,
    )  # novo | qualificado | agendado | proposta | ganho | perdido
    estimated_value_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(
        String(40),
        default="organico",
        index=True,
        nullable=False,
    )
    ctwa_clid: Mapped[str | None] = mapped_column(String(160), nullable=True)
    campaign_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    assigned_to_name: Mapped[str | None] = mapped_column(String(140), nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    contact: Mapped[ConversaContact] = relationship("ConversaContact", lazy="selectin")
    stage_events: Mapped[list["ConversaLeadStageEvent"]] = relationship(
        "ConversaLeadStageEvent",
        back_populates="lead",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ConversaLeadStageEvent(Base):
    """Histórico auditável de transição de estágio de um Lead no Pipeline Kanban."""

    __tablename__ = "conversa_lead_stage_events"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_leads.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    from_stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_stage: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_type: Mapped[str] = mapped_column(
        String(30),
        default="operator",
        nullable=False,
    )  # operator | ai | system
    actor_name: Mapped[str] = mapped_column(String(140), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    lead: Mapped[ConversaLead] = relationship("ConversaLead", back_populates="stage_events")


# =========================================================================
# 8. Agenda & Compromissos (`conversa_bookings`) — Fase 3
# =========================================================================


class ConversaBooking(Base):
    """Compromisso / Reunião agendada no App Conversa (com prevenção de double-booking)."""

    __tablename__ = "conversa_bookings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_leads.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    specialist_name: Mapped[str] = mapped_column(
        String(140),
        default="Especialista Principal",
        index=True,
        nullable=False,
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="scheduled",
        index=True,
        nullable=False,
    )  # scheduled | confirmed | completed | cancelled | no_show
    meeting_provider: Mapped[str] = mapped_column(
        String(40),
        default="google_meet",
        nullable=False,
    )  # google_meet | zoom | presencial | whatsapp_call
    meeting_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    contact: Mapped[ConversaContact | None] = relationship("ConversaContact", lazy="selectin")


# =========================================================================
# 9. Agente IA, Cérebros Externos e Laboratório (`conversa_agent`) — Fase 3
# =========================================================================


class ConversaAgentConfig(Base):
    """Configuração do Agente IA de Atendimento, Coalesce e Bot API externa por Workspace."""

    __tablename__ = "conversa_agent_configs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    agent_name: Mapped[str] = mapped_column(
        String(120),
        default="Assistente Conversa IA",
        nullable=False,
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    group_sender_stamp_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    model_provider: Mapped[str] = mapped_column(String(40), default="openai", nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), default="gpt-4o-mini", nullable=False)
    system_prompt: Mapped[str] = mapped_column(
        Text,
        default="Você é um consultor prestativo e objetivo. Qualifique o cliente perguntando interesse, urgência e orçamento.",
        nullable=False,
    )
    qualification_fields: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    handoff_keywords: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    coalesce_window_ms: Mapped[int] = mapped_column(Integer, default=2500, nullable=False)
    external_bot_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    external_bot_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_bot_token_last4: Mapped[str | None] = mapped_column(String(20), nullable=True)
    voice_call_tool_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    voice_call_require_customer_reply: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    voice_call_offer_ttl_minutes: Mapped[int] = mapped_column(
        Integer, default=15, server_default="15", nullable=False
    )
    voice_call_offer_prompt: Mapped[str] = mapped_column(
        Text,
        default="Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?",
        server_default="Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?",
        nullable=False,
    )
    voice_call_trigger_keywords: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        server_default="[]",
        nullable=False,
    )


class ConversaLabRun(Base):
    """Execução de simulação no Laboratório de Testes do Agente IA com avaliação de Juiz LLM (is_test=True)."""

    __tablename__ = "conversa_lab_runs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    persona_name: Mapped[str] = mapped_column(String(120), nullable=False)
    scenario_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    customer_message: Mapped[str] = mapped_column(Text, nullable=False)
    agent_reply: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_ficha: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    judge_score: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    judge_verdict: Mapped[str] = mapped_column(
        String(30),
        default="approved",
        nullable=False,
    )  # approved | needs_improvement | failed
    judge_feedback: Mapped[str] = mapped_column(Text, nullable=False)
    is_test: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# =========================================================================
# 10. Resultados & Atribuição Meta Ads CAPI (`conversa_results`) — Fase 3
# =========================================================================


class ConversaCapiEvent(Base):
    """Registro de evento de conversão disparado para a Meta Conversions API (CAPI / ctwa_clid)."""

    __tablename__ = "conversa_capi_events"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_leads.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    event_name: Mapped[str] = mapped_column(
        String(60),
        index=True,
        nullable=False,
    )  # Lead | QualifiedLead | Schedule | Purchase
    ctwa_clid: Mapped[str | None] = mapped_column(String(160), nullable=True)
    value_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="BRL", nullable=False)
    pixel_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="sent",
        nullable=False,
    )  # sent | queued | failed
    payload_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


# =========================================================================
# 11. Pacotes de Figurinhas e Preferências por Usuário (`conversa_stickers`)
# =========================================================================


class ConversaStickerPack(Base):
    """Pacote compartilhado de figurinhas (stickers WebP) do Workspace no App Conversa."""

    __tablename__ = "conversa_sticker_packs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_conversa_sticker_pack_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(140),
        index=True,
        nullable=False,
        default=lambda: generate_fallback_slug("pacote", max_length=140),
    )
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    cover_stored_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    stickers: Mapped[list["ConversaSticker"]] = relationship(
        "ConversaSticker",
        back_populates="pack",
        cascade="all, delete-orphan",
        order_by="ConversaSticker.sort_order, ConversaSticker.created_at",
    )


class ConversaSticker(Base):
    """Figurinha individual vinculada a um pacote do Workspace e a um StoredFile WebP."""

    __tablename__ = "conversa_stickers"
    __table_args__ = (
        UniqueConstraint("pack_id", "stored_file_id", name="uq_conversa_sticker_pack_file"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    pack_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_sticker_packs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    stored_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    emojis_json: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        server_default="[]",
        nullable=False,
    )
    keywords: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_animated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    pack: Mapped[ConversaStickerPack] = relationship(
        "ConversaStickerPack",
        back_populates="stickers",
    )


class ConversaUserStickerPref(Base):
    """Favoritas e recentes individuais por usuário para figurinhas do App Conversa."""

    __tablename__ = "conversa_user_sticker_prefs"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "stored_file_id",
            name="uq_conversa_user_sticker_pref",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    stored_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sticker_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_stickers.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    is_favorite: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        index=True,
        nullable=False,
    )
    use_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class ConversaMessageTemplate(Base):
    """Templates editáveis e formatáveis (sistema e equipe) do App Conversa."""

    __tablename__ = "conversa_message_templates"
    __table_args__ = (
        UniqueConstraint("workspace_id", "key", name="uq_conversa_msg_tpl_ws_key"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[str] = mapped_column(
        String(20),
        default="custom",
        server_default="custom",
        index=True,
        nullable=False,
    )  # system | custom
    shortcut: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    default_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_variables_json: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        server_default="[]",
        nullable=False,
    )
    available_variables_json: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        server_default="[]",
        nullable=False,
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        index=True,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        index=True,
        nullable=False,
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )


# =========================================================================
# 13. Chamadas de Voz WhatsApp 1:1 & Ofertas do Agente IA (`conversa_calls`)
# =========================================================================


class ConversaCallOffer(Base):
    """Oferta de chamada de voz registrada pelo Agente IA aguardando confirmação explícita do cliente."""

    __tablename__ = "conversa_call_offers"
    __table_args__ = (
        Index("ix_conversa_call_offers_ws_status", "workspace_id", "status"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_threads.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default="pending_confirmation",
        server_default="pending_confirmation",
        index=True,
        nullable=False,
    )  # pending_confirmation | consumed | expired | cancelled
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_to_customer: Mapped[str | None] = mapped_column(Text, nullable=True)
    offered_by: Mapped[str] = mapped_column(
        String(60),
        default="ai_agent",
        server_default="ai_agent",
        nullable=False,
    )
    offered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        index=True,
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    confirmation_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)


class ConversaCall(Base):
    """Histórico e estado de chamadas de voz 1:1 do WhatsApp (sem gravação de áudio na v1)."""

    __tablename__ = "conversa_calls"
    __table_args__ = (
        Index("ix_conversa_calls_ws_status", "workspace_id", "status"),
        Index("ix_conversa_calls_ws_wa_call", "workspace_id", "whatsapp_call_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    thread_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_threads.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    operator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    ai_offer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_call_offers.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    whatsapp_call_id: Mapped[str | None] = mapped_column(
        String(140),
        index=True,
        nullable=True,
    )
    direction: Mapped[str] = mapped_column(
        String(24),
        index=True,
        nullable=False,
    )  # inbound | outbound | ai_handoff
    status: Mapped[str] = mapped_column(
        String(32),
        default="ringing",
        server_default="ringing",
        index=True,
        nullable=False,
    )  # ringing | handoff_pending | connecting | active | reconnecting | ended | rejected | missed | failed
    peer_jid: Mapped[str | None] = mapped_column(String(160), nullable=True)
    peer_phone: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    peer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    ai_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    muted: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )
    end_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duration_seconds: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    telemetry_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        server_default="{}",
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        index=True,
        nullable=False,
    )
    answered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    timeline_message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )


