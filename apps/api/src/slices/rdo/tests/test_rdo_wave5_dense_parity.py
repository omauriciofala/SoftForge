from __future__ import annotations

import uuid
from io import BytesIO
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo.models import RdoEvidencia, RdoObra, RdoUserProfile
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


def _jpeg_bytes(color: tuple[int, int, int] = (30, 90, 160)) -> bytes:
    img = PILImage.new("RGB", (320, 240), color=color)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


async def _seed_wave5_env(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Workspace, User, RdoObra]:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    admin = User(
        id=uuid.uuid4(),
        email="admin-w5@redepronta.com",
        hashed_password=get_password_hash("AdminW5!123"),
        full_name="ADMIN ONDA 5",
        is_active=True,
    )
    db_session.add(admin)
    await db_session.flush()

    ws = Workspace(id=uuid.uuid4(), name="Rede Pronta", slug="rdp", owner_id=admin.id)
    db_session.add(ws)
    await db_session.flush()

    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=admin.id,
            role=WorkspaceRole.OWNER,
            allowed_modules=None,
        )
    )
    db_session.add(
        RdoUserProfile(
            workspace_id=ws.id,
            user_id=admin.id,
            perfil="admin",
            login_alias="admin-w5",
            apelido_rdo="ADMIN W5",
            ativo=True,
        )
    )
    obra = RdoObra(
        workspace_id=ws.id,
        nome="Obra Paridade Densa",
        codigo_projeto="PRJ-W5",
        eps="MR FIBER",
        ativa=True,
    )
    db_session.add(obra)
    await db_session.commit()
    return ws, admin, obra


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "admin-w5@redepronta.com", "password": "AdminW5!123"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_reordenar_fotos_previa_2_niveis_e_pdf_2_4_6(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida reordenação manual in-place, prévia em 2 níveis e PDF 2/4/6 fotos por página."""
    _ws, _admin, obra = await _seed_wave5_env(db_session, tmp_path, monkeypatch)
    headers = await _auth_headers(client)

    # Faz upload de 3 fotos distintas (CTO, Bobina 48 FO e 1 oculta)
    uploads = [
        ("cto1.jpg", (20, 80, 140), "fusao", "CTO - Identificação da Caixa", "POP01-A01-P01-CTO01", True),
        ("bob1.jpg", (140, 80, 20), "lancamento", "Bobina 48 FO", "BOB-48", True),
        ("oculta.jpg", (80, 140, 20), "fusao", "CEOSP - Panorâmica", "POP01-A01-P02-SP01", False),
    ]
    created_ids: list[str] = []
    for fname, color, secao, elem, nome_el, inc in uploads:
        r = await client.post(
            f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
            headers=headers,
            files={"file": (fname, _jpeg_bytes(color), "image/jpeg")},
            data={
                "secao": secao,
                "data_msg": "2026-12-20",
                "elemento": elem,
                "nome_elemento": nome_el,
                "incluir_relatorio": "true" if inc else "false",
            },
        )
        assert r.status_code == 201, r.text
        created_ids.append(r.json()["id"])

    # 1. Reordenação manual (inverte ordem das 3 fotos)
    reordered_ids = [created_ids[2], created_ids[0], created_ids[1]]
    r_ord = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/fotos/reordenar",
        headers=headers,
        json={"evidencia_ids": reordered_ids},
    )
    assert r_ord.status_code == 200, r_ord.text
    ord_data = r_ord.json()
    assert ord_data["total_reordenadas"] == 3
    assert [item["posicao"] for item in ord_data["ordem"]] == [1, 2, 3]

    # Confirma persistência no banco
    evs = (
        await db_session.execute(
            select(RdoEvidencia).where(RdoEvidencia.obra_id == obra.id)
        )
    ).scalars().all()
    pos_by_id = {str(e.id): e.posicao for e in evs}
    assert pos_by_id[reordered_ids[0]] == 1
    assert pos_by_id[reordered_ids[1]] == 2
    assert pos_by_id[reordered_ids[2]] == 3

    # 2. Prévia 2 níveis sem ocultas (retorna 2 fotos: CTO + Bobina)
    r_prev1 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/relatorio-fotografico/previa",
        headers=headers,
        json={
            "modo_periodo": "mes",
            "ano": 2026,
            "mes": 12,
            "incluir_ocultas": False,
        },
    )
    assert r_prev1.status_code == 200, r_prev1.text
    prev1 = r_prev1.json()
    assert prev1["total_fotos"] == 2
    assert prev1["por_grupo"]["CTO"] == 1
    assert prev1["por_grupo"]["__bobinas__"] == 1

    # 3. Prévia filtrando grupo __bobinas__
    r_prev2 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/relatorio-fotografico/previa",
        headers=headers,
        json={
            "modo_periodo": "intervalo",
            "data_inicio": "2026-12-01",
            "data_fim": "2026-12-31",
            "grupos_tipo": ["__bobinas__"],
            "incluir_ocultas": False,
        },
    )
    assert r_prev2.status_code == 200, r_prev2.text
    assert r_prev2.json()["total_fotos"] == 1

    # 4. Prévia com incluir_ocultas=True retorna todas as 3
    r_prev3 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/relatorio-fotografico/previa",
        headers=headers,
        json={
            "modo_periodo": "mes",
            "ano": 2026,
            "mes": 12,
            "incluir_ocultas": True,
        },
    )
    assert r_prev3.status_code == 200, r_prev3.text
    assert r_prev3.json()["total_fotos"] == 3

    # 5. Geração de PDF com 2, 4 e 6 fotos por página e ordenação por posição
    for fpp in (2, 4, 6):
        r_pdf = await client.post(
            f"/api/v1/rdo/obras/{obra.id}/relatorio-fotografico/pdf",
            headers=headers,
            json={
                "modo_periodo": "mes",
                "ano": 2026,
                "mes": 12,
                "incluir_ocultas": True,
                "fotos_por_pagina": fpp,
                "ordenacao": "posicao",
                "mostrar_prestador": True,
                "mostrar_legenda": True,
            },
        )
        assert r_pdf.status_code == 200, r_pdf.text
        assert r_pdf.headers["content-type"].startswith("application/pdf")
        assert r_pdf.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_mesa_segmentos_detalhes_e_pdf_recusados_parametrizado(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida filtros POP/ÁREA/PORTA + segmentos_disponiveis, /detalhes e PDF recusados parametrizado."""
    _ws, _admin, obra = await _seed_wave5_env(db_session, tmp_path, monkeypatch)
    headers = await _auth_headers(client)

    # Cadastra 2 elementos com códigos hierárquicos distintos
    r_el1 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos",
        headers=headers,
        json={"codigo": "POP01-FH01-P01-CTO01", "tipo": "CTO", "qtd_fusoes": 12},
    )
    assert r_el1.status_code == 201, r_el1.text
    el1_id = r_el1.json()["id"]

    r_el2 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos",
        headers=headers,
        json={"codigo": "POP02-FH03-P04-CTO05", "tipo": "CTO", "qtd_fusoes": 6},
    )
    assert r_el2.status_code == 201, r_el2.text

    # Anexa 1 foto para el1
    r_up = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers,
        files={"file": ("el1.jpg", _jpeg_bytes((10, 120, 90)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-12-20",
            "elemento": "CTO",
            "nome_elemento": "POP01-FH01-P01-CTO01",
            "incluir_relatorio": "true",
        },
    )
    assert r_up.status_code == 201, r_up.text

    # 1. GET /mesa/elementos retorna segmentos_disponiveis e filtra por pop
    r_list = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos",
        headers=headers,
        params={"pop": "POP01"},
    )
    assert r_list.status_code == 200, r_list.text
    list_data = r_list.json()
    assert "segmentos_disponiveis" in list_data
    assert "POP01" in list_data["segmentos_disponiveis"]["pops"]
    assert "POP02" in list_data["segmentos_disponiveis"]["pops"]
    assert len(list_data["itens"]) == 1
    assert list_data["itens"][0]["codigo"] == "POP01-FH01-P01-CTO01"

    # 2. Reprova el1 com tipo_pendencia SEM_EVIDENCIA
    r_rep = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{el1_id}/reprovar",
        headers=headers,
        json={"motivo": "Falta foto da medição óptica", "tipo_pendencia": "SEM_EVIDENCIA"},
    )
    assert r_rep.status_code == 200, r_rep.text

    # 3. GET /mesa/elementos/{id}/detalhes retorna elemento, data_corte_reprovacao, evidencias e historico
    r_det = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{el1_id}/detalhes",
        headers=headers,
    )
    assert r_det.status_code == 200, r_det.text
    det = r_det.json()
    assert det["elemento"]["id"] == el1_id
    assert det["elemento"]["status"] == "reprovado"
    assert det["data_corte_reprovacao"] is not None
    assert len(det["evidencias"]) == 1
    assert len(det["historico"]) >= 1
    assert det["historico"][0]["tipo_pendencia"] == "SEM_EVIDENCIA"

    # 4. GET /mesa/recusados/pdf parametrizado com tipo_pendencia e incluir_fotos=false
    r_pdf = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/recusados/pdf",
        headers=headers,
        params={
            "tipo_pendencia": "SEM_EVIDENCIA",
            "somente_abertas": "true",
            "incluir_fotos": "false",
        },
    )
    assert r_pdf.status_code == 200, r_pdf.text
    assert r_pdf.headers["content-type"].startswith("application/pdf")
    assert r_pdf.content.startswith(b"%PDF")

