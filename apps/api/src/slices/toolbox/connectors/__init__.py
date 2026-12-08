"""Tipos compartilhados pelos conectores de extração de e-mail do ToolBox."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FetchedEmail:
    """Representação normalizada de uma mensagem extraída antes da ingestão no Stalwart."""

    external_key: str
    raw_rfc822: bytes
    size_bytes: int
    received_at: str | None = None
    keywords: dict[str, bool] = field(default_factory=dict)
    system_roles: list[str] = field(default_factory=list)
    custom_labels: list[str] = field(default_factory=list)
    folder_label: str = "Caixa"
    message_id_header: str | None = None
    subject: str | None = None
