import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StorageFileModuleLink, StorageShareLink, StoredFile
from src.slices.suprimentos.models import SuprimentosMaterial, SuprimentosRfoCheck


async def _setup_workspace(client: AsyncClient) -> tuple[str, str, dict[str, str]]:
    unique_email = f"wave3_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Wave3 Tester"},
    )
    assert reg.status_code in (200, 201)
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace Wave3 {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], user_id, headers


@pytest.mark.asyncio
async def test_wave3_evidence_classifications_and_applied_services_crud(
    client: AsyncClient,
) -> None:
    workspace_id, _user_id, headers = await _setup_workspace(client)
    other_ws_id, _other_uid, other_headers = await _setup_workspace(client)

    # 1. CRUD Classificações de Evidências
    ec_create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications",
        headers=headers,
        json={
            "name": "Antes do Reparo",
            "color": "#DC2626",
            "icon": "camera",
            "sort_order": 1,
            "is_active": True,
            "legacy_id": 101,
        },
    )
    assert ec_create.status_code == 200
    ec = ec_create.json()
    assert ec["name"] == "Antes do Reparo"
    assert ec["color"] == "#DC2626"
    ec_id = ec["id"]

    ec_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications",
        headers=headers,
    )
    assert ec_list.status_code == 200
    assert any(item["id"] == ec_id for item in ec_list.json())

    ec_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications/{ec_id}",
        headers=headers,
        json={"name": "Durante Execução", "color": "#D97706", "sort_order": 2},
    )
    assert ec_upd.status_code == 200
    assert ec_upd.json()["name"] == "Durante Execução"
    assert ec_upd.json()["color"] == "#D97706"

    # Isolamento multi-tenant nas classificações
    cross_ec = await client.put(
        f"/api/v1/workspaces/{other_ws_id}/tickets/evidence-classifications/{ec_id}",
        headers=other_headers,
        json={"name": "Invadido"},
    )
    assert cross_ec.status_code == 404

    cross_ec_user = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications",
        headers=other_headers,
    )
    assert cross_ec_user.status_code == 403

    # 2. Cria Serviço LPU no Suprimentos + Técnico/Colaborador no Cadastro Único de Pessoas + Chamado
    lpu_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/services",
        headers=headers,
        json={
            "code": "LPU-FUSAO-01",
            "name": "Fusão de Fibra Óptica",
            "unit_price": 120.0,
            "target_percent": 50.0,
        },
    )
    assert lpu_resp.status_code in (200, 201)
    lpu_id = lpu_resp.json()["id"]

    person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Carlos Emenda",
            "profile_name": "Carlos Emenda",
            "person_type": "PF",
            "is_employee": True,
        },
    )
    assert person_resp.status_code in (200, 201)
    technician_person_id = person_resp.json()["id"]

    tck_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items",
        headers=headers,
        json={
            "title": "Rompimento Backbone Anel Norte",
            "rfo_reason": "Descarga atmosférica",
            "rfo_cause": "Cabo rompido entre postes 12 e 13",
            "rfo_tasks": "Lançamento de 200m e 12 fusões",
            "gps_lat": "-19.9167",
            "gps_lng": "-43.9345",
        },
    )
    assert tck_resp.status_code == 200
    tck = tck_resp.json()
    assert tck["access_code"] and len(tck["access_code"]) == 8
    ticket_id = tck["id"]

    # 3. Adiciona serviço LPU omitindo código/descrição/preços -> preenche automaticamente do LPU
    svc1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services",
        headers=headers,
        json={
            "service_id": lpu_id,
            "technician_person_id": technician_person_id,
            "quantity": 3.0,
            "is_cable_launch": False,
            "add_worker": True,
        },
    )
    assert svc1_resp.status_code == 200
    svc1 = svc1_resp.json()
    assert svc1["service_code"] == "LPU-FUSAO-01"
    assert svc1["service_description"] == "Fusão de Fibra Óptica"
    assert svc1["company_price"] == 120.0
    assert svc1["worker_price"] == 60.0
    assert svc1["total_company"] == 360.0
    assert svc1["total_worker"] == 180.0
    assert svc1["technician_name"] == "CARLOS EMENDA"

    # 4. Adiciona segundo serviço com add_worker=False -> total_worker deve ser 0.0
    svc2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services",
        headers=headers,
        json={
            "service_code": "CABO-200",
            "service_description": "Lançamento Cabo AS80 200m",
            "quantity": 2.0,
            "company_price": 250.0,
            "worker_price": 100.0,
            "is_cable_launch": True,
            "add_worker": False,
        },
    )
    assert svc2_resp.status_code == 200
    svc2 = svc2_resp.json()
    assert svc2["total_company"] == 500.0
    assert svc2["total_worker"] == 0.0
    assert svc2["is_cable_launch"] is True

    # Atualiza svc2 habilitando add_worker=True
    svc2_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services/{svc2['id']}",
        headers=headers,
        json={"add_worker": True, "quantity": 1.5},
    )
    assert svc2_upd.status_code == 200
    assert svc2_upd.json()["total_company"] == 375.0
    assert svc2_upd.json()["total_worker"] == 150.0

    # Listagem e bootstrap refletem totais consolidados
    svc_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services",
        headers=headers,
    )
    assert svc_list.status_code == 200
    assert len(svc_list.json()) == 2

    boot = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
            headers=headers,
        )
    ).json()
    boot_tck = next(x for x in boot["tickets"] if x["id"] == ticket_id)
    assert boot_tck["applied_services_count"] == 2
    assert boot_tck["applied_services_total_company"] == 735.0
    assert boot_tck["applied_services_total_worker"] == 330.0
    assert any(x["id"] == lpu_id for x in boot["lpu_services"])
    assert any(x["id"] == ec_id for x in boot["evidence_classifications"])

    # Isolamento cross-tenant em serviços aplicados
    cross_svc = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/tickets/items/{ticket_id}/services",
        headers=other_headers,
        json={"service_description": "Tentativa indevida", "quantity": 1},
    )
    assert cross_svc.status_code == 404

    # Remoção
    del_svc2 = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services/{svc2['id']}",
        headers=headers,
    )
    assert del_svc2.status_code == 204

    del_ec = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications/{ec_id}",
        headers=headers,
    )
    assert del_ec.status_code == 204


@pytest.mark.asyncio
async def test_wave3_timelines_rdo_authenticated_vs_public_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    workspace_id, user_id, headers = await _setup_workspace(client)
    other_ws_id, _other_uid, other_headers = await _setup_workspace(client)

    # 1. Cria classificação de evidência + POP Point + Chamado com Occur e Task
    ec_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/evidence-classifications",
        headers=headers,
        json={"name": "Depois do Reparo", "color": "#16A34A", "sort_order": 1},
    )
    assert ec_resp.status_code == 200
    ec_id = ec_resp.json()["id"]

    pt_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-points",
        headers=headers,
        json={"name": "POP Pampulha Core", "city": "Belo Horizonte", "state": "MG"},
    )
    assert pt_resp.status_code == 200
    point_id = pt_resp.json()["id"]

    tck_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items",
        headers=headers,
        json={
            "title": "Manutenção Caixa CEO-09",
            "pop_a_point_id": point_id,
            "rfo_reason": "Atenuação elevada",
            "rfo_cause": "Água na caixa de emenda",
            "rfo_tasks": "Refeitas 8 fusões e vedação",
            "closing_description": "Link restabelecido com -17.4 dBm",
            "notes": "OBSERVACAO INTERNA SIGILOSA DO BACKOFFICE",
            "dispatch_field_occur": True,
            "create_backoffice_task": True,
        },
    )
    assert tck_resp.status_code == 200
    tck = tck_resp.json()
    ticket_id = tck["id"]
    access_code = tck["access_code"]
    assert access_code

    svc_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/services",
        headers=headers,
        json={
            "service_code": "LPU-RDO-01",
            "service_description": "Fusão óptica emergencial",
            "quantity": 1,
            "company_price": 500.0,
            "worker_price": 220.0,
            "add_worker": True,
        },
    )
    assert svc_resp.status_code == 200

    boot = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
            headers=headers,
        )
    ).json()
    occur_id = next(oc["id"] for oc in boot["field_occurs"] if oc["ticket_id"] == ticket_id)
    task_id = next(tk["id"] for tk in boot["tasks"] if tk["ticket_id"] == ticket_id)
    assert any(p["id"] == point_id for p in boot["pop_points"])

    # 2. Eventos na timeline de Ticket, Occur e Task (públicos vs internos)
    ev_pub_tck = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/timeline",
        headers=headers,
        json={
            "message": "Evidência pública da caixa vedada",
            "is_internal": False,
            "evidence_classification_id": ec_id,
            "attachments": [
                {
                    "id": "att-pub-1",
                    "filename": "caixa_vedada.jpg",
                    "url": "/api/v1/workspaces/privado/nao-deve-vazar.jpg",
                }
            ],
        },
    )
    assert ev_pub_tck.status_code == 200
    assert ev_pub_tck.json()["evidence_classification_name"] == "Depois do Reparo"
    assert len(ev_pub_tck.json()["attachments"]) == 1

    ev_priv_tck = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/timeline",
        headers=headers,
        json={
            "message": "SEGREDO INTERNO: Margem negociada e custo real R$ 50",
            "is_internal": True,
            "attachments": [{"id": "att-int-1", "filename": "planilha_custos_interna.xlsx"}],
        },
    )
    assert ev_priv_tck.status_code == 200
    assert ev_priv_tck.json()["is_internal"] is True

    ev_occ_pub = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/occurs/{occur_id}/timeline",
        headers=headers,
        json={
            "message": "Equipe chegou ao local da CEO-09",
            "is_internal": False,
            "evidence_classification_id": ec_id,
        },
    )
    assert ev_occ_pub.status_code == 200
    assert ev_occ_pub.json()["field_occur_id"] == occur_id

    ev_occ_priv = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/occurs/{occur_id}/timeline",
        headers=headers,
        json={
            "message": "SEGREDO INTERNO OCCUR: Técnico reclamou do cliente",
            "is_internal": True,
        },
    )
    assert ev_occ_priv.status_code == 200

    ev_task_priv = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/tasks/{task_id}/timeline",
        headers=headers,
        json={
            "message": "SEGREDO INTERNO TASK: Auditoria financeira interna",
            "is_internal": True,
        },
    )
    assert ev_task_priv.status_code == 200
    assert ev_task_priv.json()["task_id"] == task_id

    # 3. Vincula 2 arquivos via StorageFileModuleLink (1 com ShareLink público, 1 sem ShareLink)
    ws_uuid = uuid.UUID(workspace_id)
    uid_uuid = uuid.UUID(user_id)
    other_ws_uuid = uuid.UUID(other_ws_id)

    storage_root = get_local_storage_root()
    priv_rel_path = f"test/rdo_priv_{uuid.uuid4().hex}.pdf"
    priv_disk_path = storage_root / priv_rel_path
    priv_disk_path.parent.mkdir(parents=True, exist_ok=True)
    priv_disk_path.write_bytes(b"%PDF-1.4 RDO TEST")

    sf_shared = StoredFile(
        workspace_id=ws_uuid,
        uploaded_by_user_id=uid_uuid,
        filename="foto_otdr_compartilhada.pdf",
        content_type="application/pdf",
        file_size_bytes=2048,
        storage_backend="local",
        storage_path="test/foto_otdr_compartilhada.pdf",
        is_public=False,
    )
    sf_private = StoredFile(
        workspace_id=ws_uuid,
        uploaded_by_user_id=uid_uuid,
        filename="contrato_sigiloso.pdf",
        content_type="application/pdf",
        file_size_bytes=len(b"%PDF-1.4 RDO TEST"),
        storage_backend="local",
        storage_path=priv_rel_path,
        is_public=False,
    )
    sf_internal_only = StoredFile(
        workspace_id=ws_uuid,
        uploaded_by_user_id=uid_uuid,
        filename="somente_interno.pdf",
        content_type="application/pdf",
        file_size_bytes=128,
        storage_backend="local",
        storage_path=priv_rel_path,
        is_public=False,
    )
    sf_other_tenant = StoredFile(
        workspace_id=other_ws_uuid,
        uploaded_by_user_id=uid_uuid,
        filename="outro_tenant.pdf",
        content_type="application/pdf",
        file_size_bytes=128,
        storage_backend="local",
        storage_path=priv_rel_path,
        is_public=False,
    )
    db_session.add_all([sf_shared, sf_private, sf_internal_only, sf_other_tenant])
    await db_session.flush()

    ev_internal_with_file = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/timeline",
        headers=headers,
        json={
            "message": "SEGREDO INTERNO COM ANEXO: não deve aparecer no RDO público",
            "is_internal": True,
            "attachments": [
                {
                    "id": str(sf_internal_only.id),
                    "stored_file_id": str(sf_internal_only.id),
                    "filename": "somente_interno.pdf",
                    "url": f"/api/v1/storage/files/{sf_internal_only.id}/download",
                }
            ],
        },
    )
    assert ev_internal_with_file.status_code == 200

    db_session.add_all(
        [
            StorageFileModuleLink(
                workspace_id=ws_uuid,
                file_id=sf_shared.id,
                module_key="tickets",
                context_group="entity",
                context_id=ticket_id,
                caption="Laudo OTDR público",
                sender_name="NOC",
                occurred_at=datetime.now(UTC),
            ),
            StorageFileModuleLink(
                workspace_id=ws_uuid,
                file_id=sf_private.id,
                module_key="tickets",
                context_group="entity",
                context_id=ticket_id,
                caption="Foto/Documento vinculado ao RDO",
                sender_name="Financeiro",
                occurred_at=datetime.now(UTC),
            ),
            StorageShareLink(
                workspace_id=ws_uuid,
                token=f"sh_{uuid.uuid4().hex[:12]}",
                file_id=sf_shared.id,
                created_by_user_id=uid_uuid,
                is_active=True,
            ),
        ]
    )
    mat_rfo = SuprimentosMaterial(
        workspace_id=ws_uuid,
        code="MAT-CEO-09",
        name="Cabo Óptico AS80 12FO",
    )
    db_session.add(mat_rfo)
    await db_session.flush()
    db_session.add(
        SuprimentosRfoCheck(
            workspace_id=ws_uuid,
            protocol="RAM-0001",
            work_order_ref=tck["protocol"],
            material_id=mat_rfo.id,
            quantity_applied=120.0,
            serial_number="SN-RFO-123",
            notes="Baixa oficial de campo via Auditoria RAM",
        )
    )
    await db_session.commit()

    # Também cria ticket em outro tenant para garantir que RDO público não vaze outro tenant
    other_tck = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/tickets/items",
        headers=other_headers,
        json={"title": "Chamado Outro Tenant Sigiloso"},
    )
    assert other_tck.status_code == 200

    # 4. RDO Autenticado -> inclui mensagens internas + URLs privadas de download
    auth_rdo_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/items/{ticket_id}/rdo",
        headers=headers,
    )
    assert auth_rdo_resp.status_code == 200
    auth_rdo = auth_rdo_resp.json()
    assert auth_rdo["is_public_view"] is False
    assert auth_rdo["total_company_services"] == 500.0
    assert auth_rdo["total_worker_services"] == 220.0
    assert len(auth_rdo["tasks"]) >= 1
    assert auth_rdo["ticket"]["notes"] == "OBSERVACAO INTERNA SIGILOSA DO BACKOFFICE"
    assert auth_rdo["ticket"]["pop_a_point_name"] == "POP Pampulha Core"
    assert auth_rdo["ticket"]["attachments_count"] == 2
    assert len(auth_rdo["materials"]) == 1
    assert auth_rdo["materials"][0]["code"] == "MAT-CEO-09"
    assert auth_rdo["materials"][0]["name"] == "Cabo Óptico AS80 12FO"
    assert auth_rdo["materials"][0]["quantity"] == 120.0
    assert auth_rdo["materials"][0]["serial_number"] == "SN-RFO-123"
    auth_messages = [m["message"] for m in auth_rdo["timeline"]]
    assert any("SEGREDO INTERNO:" in m for m in auth_messages)
    assert any("SEGREDO INTERNO OCCUR:" in m for m in auth_messages)
    assert any("SEGREDO INTERNO TASK:" in m for m in auth_messages)
    auth_priv_file = next(
        a for a in auth_rdo["attachments"] if a["filename"] == "contrato_sigiloso.pdf"
    )
    assert auth_priv_file["url"] == f"/api/v1/storage/files/{sf_private.id}/download"

    # 5. RDO Público (sem auth via access_code) -> NÃO vaza is_internal=True nem URL privada
    pub_rdo_resp = await client.get(f"/api/v1/tickets/public/rdo/{access_code}")
    assert pub_rdo_resp.status_code == 200
    pub_rdo = pub_rdo_resp.json()
    assert pub_rdo["is_public_view"] is True
    assert pub_rdo["ticket"]["id"] == ticket_id
    # Redação comercial e interna no RDO público: mantém Total Empresa, zera repasse técnico e oculta tasks/notes
    assert pub_rdo["total_company_services"] == 500.0
    assert pub_rdo["total_worker_services"] == 0.0
    assert pub_rdo["ticket"]["applied_services_total_worker"] == 0.0
    assert pub_rdo["tasks"] == []
    assert pub_rdo["ticket"]["tasks_count"] == 0
    assert pub_rdo["ticket"]["notes"] is None
    assert len(pub_rdo["applied_services"]) == 1
    assert pub_rdo["applied_services"][0]["total_company"] == 500.0
    assert pub_rdo["applied_services"][0]["worker_price"] == 0.0
    assert pub_rdo["applied_services"][0]["total_worker"] == 0.0
    assert pub_rdo["applied_services"][0]["technician_name"] is None
    assert len(pub_rdo["materials"]) == 1
    assert pub_rdo["materials"][0]["code"] == "MAT-CEO-09"

    pub_messages = [m["message"] for m in pub_rdo["timeline"]]
    assert "Evidência pública da caixa vedada" in pub_messages
    assert "Equipe chegou ao local da CEO-09" in pub_messages
    assert not any("SEGREDO INTERNO" in m for m in pub_messages)
    assert not any(m["is_internal"] for m in pub_rdo["timeline"])
    assert not any(m["is_internal"] for m in pub_rdo["ticket"]["timeline"])
    for oc in pub_rdo["occurs"]:
        assert not any(m["is_internal"] for m in oc["timeline"])
    for tk in pub_rdo["tasks"]:
        assert not any(m["is_internal"] for m in tk["timeline"])

    # Anexo de evento interno NÃO pode aparecer no RDO público
    pub_att_names = [a["filename"] for a in pub_rdo["attachments"]]
    assert "planilha_custos_interna.xlsx" not in pub_att_names
    assert "somente_interno.pdf" not in pub_att_names
    assert "foto_otdr_compartilhada.pdf" in pub_att_names

    # Arquivo com share link mantém URL pública de share; arquivo vinculado ao RDO recebe
    # URL contextual pública /api/v1/tickets/public/rdo/{access_code}/attachments/{file_id};
    # anexo de timeline com URL mock privada sem UUID tem url=None
    pub_shared_att = next(
        a for a in pub_rdo["attachments"] if a["filename"] == "foto_otdr_compartilhada.pdf"
    )
    assert pub_shared_att["url"] is not None
    assert "/api/v1/storage/share/" in pub_shared_att["url"]

    pub_priv_att = next(
        a for a in pub_rdo["attachments"] if a["filename"] == "contrato_sigiloso.pdf"
    )
    assert (
        pub_priv_att["url"]
        == f"/api/v1/tickets/public/rdo/{access_code}/attachments/{sf_private.id}"
    )

    try:
        dl_pub_resp = await client.get(pub_priv_att["url"])
        assert dl_pub_resp.status_code == 200
        assert dl_pub_resp.content == b"%PDF-1.4 RDO TEST"

        dl_other_resp = await client.get(
            f"/api/v1/tickets/public/rdo/{access_code}/attachments/{sf_other_tenant.id}"
        )
        assert dl_other_resp.status_code == 404

        dl_internal_resp = await client.get(
            f"/api/v1/tickets/public/rdo/{access_code}/attachments/{sf_internal_only.id}"
        )
        assert dl_internal_resp.status_code == 404
    finally:
        priv_disk_path.unlink(missing_ok=True)

    pub_tl_att = next(a for a in pub_rdo["attachments"] if a["filename"] == "caixa_vedada.jpg")
    assert pub_tl_att["url"] is None

    # 6. Access code inválido retorna 404
    not_found = await client.get("/api/v1/tickets/public/rdo/INEXISTENTE99")
    assert not_found.status_code == 404
