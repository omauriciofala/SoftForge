"""Testes unitários e de banco para `src.core.slugs`."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.slugs import (
    generate_fallback_slug,
    generate_unique_slug,
    is_uuid_like,
    make_unique_slug,
    slugify_kebab,
    try_parse_uuid,
)
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StorageFolder
from src.slices.workspaces.models import Workspace


def test_slugify_kebab_normalizes_ptbr_accents_punctuation_and_limits() -> None:
    assert slugify_kebab("Olá, Mundo & Ação 2026!") == "ola-mundo-acao-2026"
    assert slugify_kebab("   ___---   ", fallback="Pasta Padrão") == "pasta-padrao"
    truncated = slugify_kebab("arquivo-muito-grande-com-palavras", max_length=12)
    assert len(truncated) <= 12
    assert not truncated.endswith("-")
    assert truncated == "arquivo-muit"


def test_make_unique_slug_deduplicates_case_insensitively() -> None:
    used = {"Contratos", "contratos-2", "CONTratos-3"}
    assert make_unique_slug("Contratos", used) == "contratos-4"
    bounded = make_unique_slug("abcdef", {"abcdef", "abcd-2"}, max_length=6)
    assert bounded == "abcd-3"
    assert len(bounded) <= 6


def test_uuid_helpers_and_fallback_slug() -> None:
    uid = uuid.uuid4()
    assert try_parse_uuid(uid) == uid
    assert try_parse_uuid(str(uid)) == uid
    assert try_parse_uuid(f"  {uid}  ") == uid
    assert try_parse_uuid("meu-slug-amigavel") is None
    assert try_parse_uuid("") is None
    assert is_uuid_like(str(uid)) is True
    assert is_uuid_like("pasta-contratos") is False

    fb = generate_fallback_slug("Pasta Especial", max_length=24)
    assert fb.startswith("pasta-especial-")
    assert len(fb) <= 24


@pytest.mark.asyncio
async def test_generate_unique_slug_respects_scope_and_exclude_id(
    db_session: AsyncSession,
) -> None:
    owner = User(
        email=f"slug_owner_{uuid.uuid4().hex[:8]}@softforge.dev",
        hashed_password="x",
        full_name="Slug Owner",
    )
    db_session.add(owner)
    await db_session.flush()

    ws = Workspace(
        name="Workspace Slugs",
        slug=f"ws-slugs-{uuid.uuid4().hex[:8]}",
        owner_id=owner.id,
    )
    db_session.add(ws)
    await db_session.flush()

    f1 = StorageFolder(
        workspace_id=ws.id,
        scope="shared",
        owner_user_id=owner.id,
        name="Contratos",
        slug="contratos",
    )
    f2_personal = StorageFolder(
        workspace_id=ws.id,
        scope="personal",
        owner_user_id=owner.id,
        name="Contratos",
        slug="contratos",
    )
    db_session.add_all([f1, f2_personal])
    await db_session.flush()

    shared_slug = await generate_unique_slug(
        db_session,
        StorageFolder,
        raw_value="Contratos",
        scope_filters=[StorageFolder.workspace_id == ws.id, StorageFolder.scope == "shared"],
        fallback="pasta",
        max_length=160,
    )
    assert shared_slug == "contratos-2"

    personal_slug_2 = await generate_unique_slug(
        db_session,
        StorageFolder,
        raw_value="Contratos",
        scope_filters=[StorageFolder.workspace_id == ws.id, StorageFolder.scope == "personal"],
        fallback="pasta",
        max_length=160,
    )
    assert personal_slug_2 == "contratos-2"

    # exclude_id mantém o mesmo slug quando o registro atual está sendo reavaliado
    kept_slug = await generate_unique_slug(
        db_session,
        StorageFolder,
        raw_value="Contratos",
        scope_filters=[StorageFolder.workspace_id == ws.id, StorageFolder.scope == "shared"],
        fallback="pasta",
        max_length=160,
        exclude_id=f1.id,
    )
    assert kept_slug == "contratos"

    # PessoasPerson também recebe slug único por workspace e aceita default automático
    p1 = PessoasPerson(workspace_id=ws.id, code=101, name="Maria Silva", slug="maria-silva")
    p2_default = PessoasPerson(workspace_id=ws.id, code=102, name="Sem Slug Explícito")
    db_session.add_all([p1, p2_default])
    await db_session.flush()
    assert p2_default.slug.startswith("pessoa-")
    person_next_slug = await generate_unique_slug(
        db_session,
        PessoasPerson,
        raw_value="Maria Silva",
        scope_filters=[PessoasPerson.workspace_id == ws.id],
        fallback="pessoa",
        max_length=180,
    )
    assert person_next_slug == "maria-silva-2"
