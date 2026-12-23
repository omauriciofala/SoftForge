from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import User
from src.slices.legendarios.deps import LegendarioActorContext
from src.slices.legendarios.events_presence_service import list_dashboard_eventos
from src.slices.legendarios.forms_reports_service import (
    build_churches_report_data,
    get_followup_reports,
)
from src.slices.legendarios.models import (
    LegendarioBase,
    LegendarioCidade,
    LegendarioEvento,
    LegendarioIgreja,
    LegendarioPatch,
    LegendarioPresenca,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.legendarios.people_service import list_legendarios_admin
from src.slices.legendarios.servos_patches_service import (
    build_patches_app_payload,
    build_servos_dashboard_payload,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StoredFile
from src.slices.workspaces.models import Workspace, WorkspaceMember


async def _seed_perf_fixture(
    db_session: AsyncSession,
) -> tuple[Workspace, LegendarioBase, User, PessoasPerson, LegendarioProfile]:
    owner = User(
        id=uuid.uuid4(),
        email=f"owner-perf-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="OWNER PERF",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(owner)
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta Perf",
        slug=f"rdp-perf-{uuid.uuid4().hex[:6]}",
        owner_id=owner.id,
    )
    db_session.add(ws)
    await db_session.flush()
    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=owner.id,
            role="owner",
            allowed_modules=None,
        )
    )
    base = LegendarioBase(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Vale das Mesas",
        slug="valedasmesas",
        cidade="Ipatinga",
        uf="MG",
        domains=["dev2.valedasmesas.com"],
        ativo=True,
        is_default=True,
    )
    db_session.add(base)
    await db_session.flush()

    # Cidades (usada e não usada)
    cid_used = LegendarioCidade(
        id=uuid.uuid4(),
        codigo_ibge=f"31{uuid.uuid4().int % 90000:05d}",
        nome="Ipatinga",
        uf="MG",
    )
    cid_unused = LegendarioCidade(
        id=uuid.uuid4(),
        codigo_ibge=f"35{uuid.uuid4().int % 90000:05d}",
        nome="São Paulo",
        uf="SP",
    )
    db_session.add_all([cid_used, cid_unused])
    await db_session.flush()

    igreja = LegendarioIgreja(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Igreja Teste",
        nome_normalizado="igreja teste",
        chave_unica=f"igreja-teste-{cid_used.id.hex[:6]}",
        cidade_id=cid_used.id,
    )
    db_session.add(igreja)
    await db_session.flush()

    # StoredFile referenciado + vários não referenciados (simulando outros slices no workspace rdp)
    img_used = StoredFile(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        uploaded_by_user_id=owner.id,
        filename="patch-top.png",
        content_type="image/png",
        file_size_bytes=1234,
        storage_backend="local",
        storage_path="ws/rdp/legendarios/patch-top.png",
        checksum_sha256="abc123",
    )
    unrelated_files = [
        StoredFile(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            uploaded_by_user_id=owner.id,
            filename=f"ticket-{i}.png",
            content_type="image/png",
            file_size_bytes=100,
            storage_backend="local",
            storage_path=f"ws/rdp/tickets/ticket-{i}.png",
            checksum_sha256=f"chk-{i}",
            entity_type="ticket",
        )
        for i in range(10)
    ]
    db_session.add_all([img_used, *unrelated_files])
    await db_session.flush()

    ev_top = LegendarioEvento(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        nome="TOP #123",
        slug="top-123",
        tipo="top",
        numero_top=123,
        sem_numero=False,
        imagem_id=img_used.id,
    )
    setor = LegendarioSetor(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Logística",
        nome_normalizado="logistica",
    )
    patch = LegendarioPatch(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        nome="Patch Missão",
        nome_normalizado="patch missao",
        categoria="especial",
        ativo=True,
    )
    db_session.add_all([ev_top, setor, patch])
    await db_session.flush()

    person_admin = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=owner.id,
        code=1,
        name="Admin Legendário",
        slug="admin-legendario",
        person_type="PF",
        status="active",
        register_date=date.today(),
        pf_birth_date=date(1990, 5, 10),
        is_user=True,
        is_contact=True,
    )
    person_pending = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        code=2,
        name="Pendente Teste",
        slug="pendente-teste",
        person_type="PF",
        status="active",
        register_date=date.today(),
        is_user=False,
        is_contact=True,
    )
    db_session.add_all([person_admin, person_pending])
    await db_session.flush()

    prof_admin = LegendarioProfile(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        person_id=person_admin.id,
        papel="administrador",
        numero_id="1001",
        evento_top_id=ev_top.id,
        igreja_id=igreja.id,
        igreja=igreja.nome,
        numero_patch_origem="oficial",
        top_patch_origem="oficial",
    )
    prof_pending = LegendarioProfile(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        person_id=person_pending.id,
        papel="legendario",
        numero_id="2002",
        numero_patch_origem="autodeclarado",
        numero_patch_validado_em=None,
    )
    servo = LegendarioServo(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        person_id=person_admin.id,
        evento_top_id=ev_top.id,
        setor_id=setor.id,
        funcao="servo",
        origem="oficial",
    )
    db_session.add_all([prof_admin, prof_pending, servo])

    # Evento com presença recorrente + ocorrência filha aberta
    ev_rec = LegendarioEvento(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        nome="Manada Recorrente",
        slug="manada-recorrente",
        tipo="encontro",
        recorrente=True,
    )
    db_session.add(ev_rec)
    await db_session.flush()

    now = datetime.now(UTC)
    pres_master = LegendarioPresenca(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        evento_id=ev_rec.id,
        recorrente=True,
        is_open=True,
    )
    db_session.add(pres_master)
    await db_session.flush()

    pres_child = LegendarioPresenca(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        base_id=base.id,
        evento_id=ev_rec.id,
        presenca_pai_id=pres_master.id,
        data_referencia=now.date(),
        recorrente=False,
        is_open=True,
        data_inicio=now - timedelta(minutes=10),
        data_fim=now + timedelta(minutes=50),
    )
    db_session.add(pres_child)
    await db_session.commit()
    return ws, base, owner, person_admin, prof_admin


def _capture_queries(session: AsyncSession) -> tuple[list[str], Any]:
    statements: list[str] = []
    sync_engine = session.bind.sync_engine if session.bind is not None else None
    assert sync_engine is not None

    def _listener(
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _listener)
    return statements, lambda: event.remove(sync_engine, "before_cursor_execute", _listener)


@pytest.mark.asyncio
async def test_patches_and_servos_avoid_stored_files_full_scan(
    db_session: AsyncSession,
) -> None:
    ws, base, _owner, person, _prof = await _seed_perf_fixture(db_session)

    stmts, stop = _capture_queries(db_session)
    try:
        payload = await build_patches_app_payload(
            db_session,
            ws.id,
            person,
            include_admin=True,
            base_id=base.id,
        )
    finally:
        stop()

    stored_file_queries = [q for q in stmts if "FROM stored_files" in q]
    assert stored_file_queries, "Esperava ao menos uma consulta pontual em stored_files"
    for q in stored_file_queries:
        # Cada query em stored_files deve filtrar por id IN/= ou entity_type (galeria)
        assert (
            "stored_files.id" in q or "entity_type" in q
        ), f"Full scan detectado em stored_files: {q}"

    assert payload["meusPatches"]["primeiro_top"]["imagem_url"] is not None
    assert len(payload["gerenciamento"]["pendentesValidacao"]) == 1
    assert payload["gerenciamento"]["pendentesValidacao"][0]["person_name"] == "PENDENTE TESTE"

    servos_payload = await build_servos_dashboard_payload(
        db_session,
        ws.id,
        base_id=base.id,
    )
    assert len(servos_payload["servos"]) == 1
    assert len(servos_payload["legendariosOpcoes"]) == 2


@pytest.mark.asyncio
async def test_legendarios_reports_and_events_avoid_full_scans_and_n_plus_one(
    db_session: AsyncSession,
) -> None:
    ws, base, owner, person, prof = await _seed_perf_fixture(db_session)
    ctx = LegendarioActorContext(
        workspace=ws,
        base=base,
        user=owner,
        member=None,
        person=person,
        profile=prof,
        papel="administrador",
    )

    # list_legendarios_admin: zero full scan em legendarios_cidades
    stmts_leg, stop_leg = _capture_queries(db_session)
    try:
        leg_res = await list_legendarios_admin(db_session, ws.id, base_id=base.id)
    finally:
        stop_leg()
    assert len(leg_res["legendarios"]) == 2
    for q in stmts_leg:
        if "FROM legendarios_cidades" in q:
            assert "legendarios_cidades.id" in q, f"Full scan em legendarios_cidades: {q}"

    # get_followup_reports + build_churches_report_data: zero full scan em legendarios_cidades e sem duplicar pessoas
    stmts_rep, stop_rep = _capture_queries(db_session)
    try:
        rep_res = await get_followup_reports(db_session, ctx)
        church_res = await build_churches_report_data(db_session, ws.id, base_id=base.id)
    finally:
        stop_rep()
    assert len(rep_res["aniversariantes"]) == 1
    assert church_res["resumo"]["total_com_igreja"] == 1
    for q in stmts_rep:
        if "FROM legendarios_cidades" in q:
            assert "legendarios_cidades.id" in q, f"Full scan em legendarios_cidades: {q}"

    # list_dashboard_eventos: apenas 1 SELECT em legendarios_presencas (usa preloaded_children)
    stmts_ev, stop_ev = _capture_queries(db_session)
    try:
        ev_res = await list_dashboard_eventos(db_session, ctx)
    finally:
        stop_ev()
    pres_selects = [q for q in stmts_ev if "FROM legendarios_presencas" in q and "pessoas" not in q]
    assert len(pres_selects) == 1, f"Esperava 1 SELECT em legendarios_presencas, obteve {len(pres_selects)}: {pres_selects}"
    rec_item = next(e for e in ev_res["eventos"] if e["slug"] == "manada-recorrente")
    assert rec_item["has_open_presence"] is True
