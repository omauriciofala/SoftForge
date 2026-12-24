from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.text import (
    matches_search,
    normalize_search_text,
    normalize_uppercase_text,
    strip_accents,
    unaccent_ilike,
)
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import Workspace


def test_normalize_uppercase_text_preserves_ptbr_accents_and_cedilla() -> None:
    assert normalize_uppercase_text("  joão   da conceição ") == "JOÃO DA CONCEIÇÃO"
    assert normalize_uppercase_text("água & café ação", max_len=11) == "ÁGUA & CAFÉ"
    assert normalize_uppercase_text("   ") is None
    assert normalize_uppercase_text(None) is None


def test_strip_accents_and_normalize_search_text_bidirectional() -> None:
    assert strip_accents("JOÃO DA CONCEIÇÃO") == "JOAO DA CONCEICAO"
    assert normalize_search_text("  João   da Conceição  ") == "joao da conceicao"
    assert normalize_search_text("CONCEIÇÃO") == normalize_search_text("conceicao")
    assert normalize_search_text("Açailândia") == "acailandia"
    assert normalize_search_text("") == ""
    assert normalize_search_text(None) == ""


def test_matches_search_accent_and_cedilla_insensitive() -> None:
    assert matches_search("conceicao", "JOÃO DA CONCEIÇÃO") is True
    assert matches_search("CONCEIÇÃO", "joao da conceicao") is True
    assert matches_search("acailandia", None, "AÇAILÂNDIA") is True
    assert matches_search("outro", "JOÃO DA CONCEIÇÃO") is False
    assert matches_search("", "QUALQUER") is True


@pytest.mark.asyncio
async def test_unaccent_ilike_sql_query_bidirectional_and_literal_escape(
    db_session: AsyncSession,
) -> None:
    owner = User(
        email=f"text_core_{uuid.uuid4().hex[:8]}@softforge.dev",
        hashed_password="x",
        full_name="Text Core Owner",
        is_active=True,
    )
    db_session.add(owner)
    await db_session.flush()

    ws = Workspace(
        name="WS Core Text",
        slug=f"ws-core-text-{uuid.uuid4().hex[:6]}",
        owner_id=owner.id,
    )
    db_session.add(ws)
    await db_session.flush()

    p1 = PessoasPerson(
        workspace_id=ws.id,
        code=1,
        name="João da Conceição",
        slug="joao-da-conceicao",
        addr_city="Açailândia",
    )
    p2 = PessoasPerson(
        workspace_id=ws.id,
        code=2,
        name="Maria 100% Promoção",
        slug="maria-promocao",
        addr_city="São Paulo",
    )
    db_session.add_all([p1, p2])
    await db_session.commit()

    # Sem acento encontra com acento/cedilha
    res_no_accent = list(
        (
            await db_session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == ws.id,
                    unaccent_ilike(PessoasPerson.name, "conceicao"),
                )
            )
        ).all()
    )
    assert [p.id for p in res_no_accent] == [p1.id]

    # Com acento/cedilha encontra independente de caixa
    res_with_accent = list(
        (
            await db_session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == ws.id,
                    unaccent_ilike(PessoasPerson.addr_city, "acailandia"),
                )
            )
        ).all()
    )
    assert [p.id for p in res_with_accent] == [p1.id]

    # Escape literal de % (não deve casar todos os registros)
    res_percent = list(
        (
            await db_session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == ws.id,
                    unaccent_ilike(PessoasPerson.name, "100%"),
                )
            )
        ).all()
    )
    assert [p.id for p in res_percent] == [p2.id]
