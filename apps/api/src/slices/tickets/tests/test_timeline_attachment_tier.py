"""Anexos da timeline levam o estado no tiering Google Drive (`storage_tier`) para o ícone de nuvem."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from src.slices.tickets.rdo_service import serialize_timeline_event


def _ev(attachments: list[dict[str, Any]]) -> Any:
    return SimpleNamespace(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        ticket_id=None,
        field_occur_id=None,
        task_id=None,
        event_type="COMMENT",
        author_name="Operador",
        message="Foto do poste",
        is_internal=False,
        evidence_classification_id=None,
        metadata_json={"attachments": attachments},
        created_at="2026-12-25T10:00:00Z",
    )


def test_serialize_timeline_event_anota_storage_tier() -> None:
    fid_nuvem, fid_local = str(uuid.uuid4()), str(uuid.uuid4())
    ev = _ev([{"stored_file_id": fid_nuvem, "filename": "a.jpg"}, {"id": fid_local}, {"url": "https://x/y.jpg"}])
    out = serialize_timeline_event(ev, tier_map={fid_nuvem: "cloud_only", fid_local: "local"})
    tiers = [a.get("storage_tier") for a in out.attachments]
    assert tiers == ["cloud_only", "local", None]
    # Sem mapa o anexo sai como estava
    assert "storage_tier" not in serialize_timeline_event(ev).attachments[0]
