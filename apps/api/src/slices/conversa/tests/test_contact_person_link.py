import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient, prefix: str = "link") -> tuple[str, dict[str, str]]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Link Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Org {prefix}", "slug": f"org-{prefix}-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    return ws_resp.json()["id"], headers


@pytest.mark.asyncio
async def test_unlinked_contacts_never_enter_pessoas_and_quick_create_requires_valid_doc(
    client: AsyncClient,
) -> None:
    """Garante invariante Conversa <-> Pessoas e validação estrita de CPF/CNPJ no create_person."""
    ws_id, headers = await _setup_workspace(client, "tngfk7")

    # 1. Criar contato sem vínculo e atualizar nome/telefone -> não cria PessoasPerson nem aparece em /pes
    ct1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Contato Sem Vinculo",
            "phone": "5531999991111",
            "wa_identity": "5531999991111@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct1.status_code == 201
    ct1_id = ct1.json()["id"]
    assert ct1.json()["person_id"] is None

    patch_plain = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct1_id}",
        json={"name": "Contato Editado Sem Vinculo", "phone": "5531999992222"},
        headers=headers,
    )
    assert patch_plain.status_code == 200
    assert patch_plain.json()["person_id"] is None

    pes_list = await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/list", headers=headers)
    assert pes_list.status_code == 200
    assert [row["name"] for row in pes_list.json()] == ["LINK TESTER"]

    pes_boot = await client.get(
        f"/api/v1/workspaces/{ws_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert pes_boot.status_code == 200
    assert [row["name"] for row in pes_boot.json()["persons"]] == ["LINK TESTER"]

    # 2. Rejeitar create_person sem doc_num, vazio, sequência repetida e DV inválido
    invalid_payloads = [
        {"name": "Sem Doc"},
        {"name": "Doc Vazio", "doc_num": ""},
        {"name": "Repetido CPF", "doc_num": "11111111111"},
        {"name": "DV CPF Invalido", "doc_num": "123.456.789-00"},
        {"name": "DV CNPJ Invalido", "doc_num": "11.222.333/0001-00"},
    ]
    for bad in invalid_payloads:
        bad_res = await client.patch(
            f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct1_id}",
            json={"name": "Teste Invalido", "create_person": bad},
            headers=headers,
        )
        assert bad_res.status_code == 422

    # 3. Criar com CPF válido inédito -> cria PF, vincula 1:1 e aparece em /pessoas
    ok_cpf = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct1_id}",
        json={
            "name": "Joao Perfil",
            "create_person": {
                "name": "Joao da Silva CPF Valido",
                "doc_num": "529.982.247-25",
                "email": "joao@exemplo.com.br",
            },
        },
        headers=headers,
    )
    assert ok_cpf.status_code == 200
    assert ok_cpf.json()["person_id"] is not None
    assert ok_cpf.json()["person_doc_num"] == "52998224725"

    # 4. Criar segundo contato e testar criação rápida com CNPJ válido + conflito 409 em documento duplicado
    ct2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Contato Empresa",
            "phone": "5531988883333",
            "wa_identity": "5531988883333@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct2.status_code == 201
    ct2_id = ct2.json()["id"]

    dup_res = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct2_id}",
        json={
            "name": "Tentativa Duplicada",
            "create_person": {
                "name": "Outro Joao",
                "doc_num": "52998224725",
            },
        },
        headers=headers,
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error"] == "PERSON_DOCUMENT_CONFLICT"

    ok_cnpj = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct2_id}",
        json={
            "name": "Empresa Teste",
            "create_person": {
                "name": "EMPRESA TESTE LTDA",
                "person_type": "PJ",
                "doc_num": "11.222.333/0001-81",
                "email": "contato@empresateste.com.br",
            },
        },
        headers=headers,
    )
    assert ok_cnpj.status_code == 200
    assert ok_cnpj.json()["person_id"] is not None
    assert ok_cnpj.json()["person_doc_num"] == "11222333000181"

    pes_after = await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/list", headers=headers)
    assert pes_after.status_code == 200
    docs = {row["doc_num"] for row in pes_after.json() if row.get("doc_num")}
    assert docs == {"52998224725", "11222333000181"}


@pytest.mark.asyncio
async def test_org_n1_channel_whatsapp_phone_and_anti_duplication(
    client: AsyncClient,
) -> None:
    """Valida vínculo Organização N:1 + 1:1, regra canal WhatsApp em ct_whatsapp_phone, 409/inbound e dedupe."""
    from sqlalchemy import select

    import src.core.database as core_db
    from src.slices.conversa.dedupe import dedupe_workspace_contacts
    from src.slices.conversa.models import ConversaContact

    ws_id, headers = await _setup_workspace(client, "g3x")

    # 1. Criar Organização PJ e Pessoa PF com telefone diferente
    pj_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "GIGA PLUS TELECOM LTDA",
            "profile_name": "Giga+",
            "person_type": "PJ",
            "doc_num": "27.865.757/0001-02",
        },
        headers=headers,
    )
    assert pj_res.status_code in (200, 201), pj_res.text
    pj_id = pj_res.json()["id"]

    pf_diff_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Carlos Diferente",
            "person_type": "PF",
            "doc_num": "52998224725",
            "ct_whatsapp_phone": "5511977776666",
        },
        headers=headers,
    )
    assert pf_diff_res.status_code in (200, 201), pf_diff_res.text
    pf_diff_id = pf_diff_res.json()["id"]

    pf_empty_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Marina Instagram",
            "person_type": "PF",
            "doc_num": "39053344705",
        },
        headers=headers,
    )
    assert pf_empty_res.status_code in (200, 201), pf_empty_res.text
    pf_empty_id = pf_empty_res.json()["id"]

    # 2. Canal WhatsApp vinculando a PF que já tem outro número: preserva ct_whatsapp_phone existente;
    # vincula simultaneamente à Organização PJ sem sujar profile_name nem whatsapp_contact_id da PJ.
    ct_wa = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "name": "Analista Giga",
            "phone": "5599990107001",
            "wa_identity": "5599990107001@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_wa.status_code == 201, ct_wa.text
    ct_wa_id = ct_wa.json()["id"]
    assert ct_wa.json()["canonical_phone"] == "5599990107001"

    link_both = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_wa_id}",
        json={
            "person_id": pf_diff_id,
            "organization_person_id": pj_id,
        },
        headers=headers,
    )
    assert link_both.status_code == 200, link_both.text
    assert link_both.json()["person_id"] == pf_diff_id
    assert link_both.json()["organization_person_id"] == pj_id
    assert link_both.json()["organization_person_name"] == "GIGA PLUS TELECOM LTDA"

    pf_after = (await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/items/{pf_diff_id}", headers=headers)).json()
    assert pf_after["ct_whatsapp_phone"] == "5511977776666"

    pj_after = (await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/items/{pj_id}", headers=headers)).json()
    assert pj_after["profile_name"] == "GIGA+"
    assert pj_after["whatsapp_contact_id"] is None
    assert len(pj_after["organization_contacts"]) == 1
    assert pj_after["organization_contacts"][0]["id"] == ct_wa_id

    # 3. Canal não-WhatsApp (instagram) NUNCA preenche ct_whatsapp_phone
    ct_ig = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "instagram",
            "name": "Marina IG",
            "wa_identity": "ig_user_998877",
        },
        headers=headers,
    )
    assert ct_ig.status_code == 201
    ct_ig_id = ct_ig.json()["id"]
    link_ig = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_ig_id}",
        json={"person_id": pf_empty_id, "organization_person_id": pj_id},
        headers=headers,
    )
    assert link_ig.status_code == 200
    pf_ig_after = (await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/items/{pf_empty_id}", headers=headers)).json()
    assert pf_ig_after["ct_whatsapp_phone"] is None

    # 4. Anti-duplicação 409 para telefone BR equivalente (sem 55 e sem 9º dígito) e reaproveitamento no inbound
    dup_phone = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "name": "Duplicado BR",
            "phone": "9990107001",
            "wa_identity": "9990107001@s.whatsapp.net",
        },
        headers=headers,
    )
    assert dup_phone.status_code == 409
    assert dup_phone.json()["error"] == "CONTACT_PHONE_CONFLICT"

    inbound_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "99990107001@s.whatsapp.net",
            "phone": "9990107001",
            "profile_name": "Outro Nome",
            "body": "Mensagem via variacao BR",
        },
        headers=headers,
    )
    assert inbound_resp.status_code == 201, inbound_resp.text
    contacts_list = (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/contacts", headers=headers)).json()
    assert len([c for c in contacts_list if "90107001" in (c.get("phone") or "")]) == 1

    # 5. Saneamento idempotente com --dry-run e --apply em duplicados pré-existentes
    async with core_db.AsyncSessionLocal() as db:
        dup_contact = ConversaContact(
            workspace_id=uuid.UUID(ws_id),
            channel="whatsapp",
            wa_identity="559990107001@s.whatsapp.net",
            phone="559990107001",
            name="Duplicado Legado",
            slug=f"dup-legado-{uuid.uuid4().hex[:6]}",
            name_source="perfil",
            source="organico",
            notes="Nota legada",
            ficha={"origem": "legado"},
        )
        db.add(dup_contact)
        await db.commit()

        dry = await dedupe_workspace_contacts(db, uuid.UUID(ws_id), apply=False)
        assert dry["duplicate_groups"] == 1
        assert dry["merged_contacts"] == 1

        applied = await dedupe_workspace_contacts(db, uuid.UUID(ws_id), apply=True)
        assert applied["duplicate_groups"] == 1
        assert applied["merged_contacts"] == 1

        remaining = list(
            (
                await db.scalars(
                    select(ConversaContact).where(ConversaContact.workspace_id == uuid.UUID(ws_id))
                )
            ).all()
        )
        assert len([c for c in remaining if c.id == uuid.UUID(ct_wa_id)]) == 1
        assert len([c for c in remaining if "90107001" in (c.phone or "")]) == 1

        # Segunda execução é idempotente (0 duplicados)
        second = await dedupe_workspace_contacts(db, uuid.UUID(ws_id), apply=True)
        assert second["duplicate_groups"] == 0


@pytest.mark.asyncio
async def test_ficha_city_safe_sync_and_contacts_search(client: AsyncClient) -> None:
    """Valida sync 1:1 de ficha.cidade <-> PessoasPerson.addr_city sem sobrescrever nem tocar N:1 e busca por cidade."""
    ws_id, headers = await _setup_workspace(client, "citysync")

    # 1. Organização PJ com addr_city diferente (N:1 nunca deve ser alterada pelo contato)
    org_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "MATRIZ PARAUAPEBAS LTDA",
            "person_type": "PJ",
            "doc_num": "27.865.757/0001-02",
            "addr_city": "Parauapebas",
            "addr_state": "PA",
        },
        headers=headers,
    )
    assert org_res.status_code in (200, 201), org_res.text
    org_id = org_res.json()["id"]

    # 2. PF sem addr_city + PF com addr_city já cadastrado
    pf_empty_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Alice Sem Cidade",
            "person_type": "PF",
            "doc_num": "52998224725",
        },
        headers=headers,
    )
    assert pf_empty_res.status_code in (200, 201)
    pf_empty_id = pf_empty_res.json()["id"]

    pf_with_city_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Bruno Com Cidade",
            "person_type": "PF",
            "doc_num": "39053344705",
            "addr_city": "São Luís",
            "addr_state": "MA",
        },
        headers=headers,
    )
    assert pf_with_city_res.status_code in (200, 201)
    pf_with_city_id = pf_with_city_res.json()["id"]

    # 3. Contato A ligado à PF sem endereço + Organização PJ -> editar ficha.cidade preenche apenas PF 1:1
    ct_a = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Alice Atendimento",
            "phone": "5599991112233",
            "wa_identity": "5599991112233@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_a.status_code == 201
    ct_a_id = ct_a.json()["id"]

    link_a = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_a_id}",
        json={
            "person_id": pf_empty_id,
            "organization_person_id": org_id,
            "ficha": {"ddd": "99", "cidade": "Imperatriz", "uf": "MA"},
        },
        headers=headers,
    )
    assert link_a.status_code == 200
    assert link_a.json()["ficha"]["cidade"] == "Imperatriz"
    assert link_a.json()["ficha"]["uf"] == "MA"
    assert link_a.json()["ficha"]["ddd"] == "99"

    pf_empty_after = (
        await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/items/{pf_empty_id}", headers=headers)
    ).json()
    assert pf_empty_after["addr_city"] == "Imperatriz"
    assert pf_empty_after["addr_state"] == "MA"

    org_after = (
        await client.get(f"/api/v1/workspaces/{ws_id}/pessoas/items/{org_id}", headers=headers)
    ).json()
    assert org_after["addr_city"] == "Parauapebas"
    assert org_after["addr_state"] == "PA"

    # 4. Contato B sem cidade na ficha vincula à PF que já tem São Luís -> herda para ficha.cidade;
    # editar cidade do contato depois NÃO sobrescreve São Luís na Pessoa.
    ct_b = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Bruno Atendimento",
            "phone": "5599990107007",
            "wa_identity": "5599990107007@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_b.status_code == 201
    ct_b_id = ct_b.json()["id"]

    link_b = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_b_id}",
        json={"person_id": pf_with_city_id},
        headers=headers,
    )
    assert link_b.status_code == 200
    assert link_b.json()["ficha"]["cidade"] == "São Luís"
    assert link_b.json()["ficha"]["uf"] == "MA"

    upd_b = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_b_id}",
        json={"ficha": {"cidade": "Açailândia", "uf": "MA"}},
        headers=headers,
    )
    assert upd_b.status_code == 200
    assert upd_b.json()["ficha"]["cidade"] == "Açailândia"

    pf_with_city_after = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/pessoas/items/{pf_with_city_id}", headers=headers
        )
    ).json()
    assert pf_with_city_after["addr_city"] == "São Luís"

    # 5. Busca de contatos por ?q=Imperatriz retorna Contato A
    search_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts?q=Imperatriz",
        headers=headers,
    )
    assert search_resp.status_code == 200
    assert [row["id"] for row in search_resp.json()] == [ct_a_id]


@pytest.mark.asyncio
async def test_person_lookup_requires_min_3_chars_and_isolates_workspace(
    client: AsyncClient,
) -> None:
    """Valida gate estrito len(q) >= 3, filtro person_type=PJ e isolamento multi-tenant no person-lookup."""
    ws_id, headers = await _setup_workspace(client, "lookup1")
    other_ws_id, other_headers = await _setup_workspace(client, "lookup2")

    pf_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Mariana Costa Silva",
            "profile_name": "Mari Costa",
            "person_type": "PF",
            "doc_num": "52998224725",
            "ct_main_email": "mariana@exemplo.com",
        },
        headers=headers,
    )
    assert pf_res.status_code in (200, 201), pf_res.text

    pj_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Mariana Engenharia Ltda",
            "person_type": "PJ",
            "doc_num": "11222333000181",
        },
        headers=headers,
    )
    assert pj_res.status_code in (200, 201), pj_res.text

    # Outro workspace não pode vazar
    other_res = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/pessoas/items",
        json={
            "name": "Mariana Outro Workspace",
            "person_type": "PF",
            "doc_num": "39053344705",
        },
        headers=other_headers,
    )
    assert other_res.status_code in (200, 201), other_res.text

    # 1. Abaixo de 3 caracteres (vazio, espaços, 1 ou 2 chars) -> sempre vazio []
    for short_q in ["", "  ", "M", "Ma", "  ma  "]:
        resp = await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/contacts/person-lookup",
            params={"q": short_q},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == []

    # 2. >= 3 caracteres retorna apenas do workspace atual
    resp_all = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/person-lookup",
        params={"q": "Mar"},
        headers=headers,
    )
    assert resp_all.status_code == 200, resp_all.text
    names_all = [row["name"] for row in resp_all.json()]
    assert names_all == ["MARIANA COSTA SILVA", "MARIANA ENGENHARIA LTDA"]

    # 3. Filtro person_type=PJ retorna somente PJ
    resp_pj = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/person-lookup",
        params={"q": "Mar", "person_type": "PJ"},
        headers=headers,
    )
    assert resp_pj.status_code == 200
    assert [row["name"] for row in resp_pj.json()] == ["MARIANA ENGENHARIA LTDA"]

    # 4. Busca por documento (3+ dígitos)
    resp_doc = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/person-lookup",
        params={"q": "529982"},
        headers=headers,
    )
    assert resp_doc.status_code == 200
    assert [row["name"] for row in resp_doc.json()] == ["MARIANA COSTA SILVA"]


@pytest.mark.asyncio
async def test_group_participants_expose_person_and_organization_links(
    client: AsyncClient,
) -> None:
    """Valida que participantes do grupo expõem person_id, organization_person_id e organization_person_name."""
    ws_id, headers = await _setup_workspace(client, "grplink")

    person_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Fernanda Pessoa Direta",
            "person_type": "PF",
            "doc_num": "52998224725",
        },
        headers=headers,
    )
    assert person_res.status_code in (200, 201), person_res.text
    person_id = person_res.json()["id"]

    org_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Construtora Alfa Ltda",
            "person_type": "PJ",
            "doc_num": "11222333000181",
        },
        headers=headers,
    )
    assert org_res.status_code in (200, 201), org_res.text
    org_id = org_res.json()["id"]

    # 1. Contato com vínculo direto a Pessoa (via PATCH após criação)
    ct_person = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Fernanda WA",
            "phone": "5511977771111",
            "wa_identity": "5511977771111@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_person.status_code == 201, ct_person.text
    ct_person_patch = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{ct_person.json()['id']}",
        json={"person_id": person_id},
        headers=headers,
    )
    assert ct_person_patch.status_code == 200, ct_person_patch.text
    assert ct_person_patch.json()["person_id"] == person_id

    # 2. Contato apenas com vínculo de Organização
    ct_org = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Roberto Obras",
            "phone": "5511977772222",
            "wa_identity": "5511977772222@s.whatsapp.net",
            "organization_person_id": org_id,
        },
        headers=headers,
    )
    assert ct_org.status_code == 201, ct_org.text

    # 3. Contato sem vínculo algum
    ct_plain = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Visitante Sem Cadastro",
            "phone": "5511977773333",
            "wa_identity": "5511977773333@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_plain.status_code == 201, ct_plain.text

    # Criar grupo e registrar mensagens inbound dos 3 remetentes
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "12036309998877@g.us",
            "instance_name": "inst-grplink",
            "subject": "Grupo Vínculos",
            "participant_count": 3,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201, grp_resp.text
    group_id = grp_resp.json()["id"]

    for sender_name, sender_phone in (
        ("Fernanda WA", "5511977771111"),
        ("Roberto Obras", "5511977772222"),
        ("Visitante Sem Cadastro", "5511977773333"),
    ):
        msg_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
            json={
                "sender_jid": f"{sender_phone}@s.whatsapp.net",
                "sender_name": sender_name,
                "sender_phone": sender_phone,
                "body": f"Oi de {sender_name}",
                "direction": "inbound",
            },
            headers=headers,
        )
        assert msg_resp.status_code == 201, msg_resp.text

    parts_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        headers=headers,
    )
    assert parts_resp.status_code == 200, parts_resp.text
    by_phone = {p["phone"]: p for p in parts_resp.json()}

    assert by_phone["5511977771111"]["person_id"] == person_id
    assert by_phone["5511977771111"]["person_name"] == "FERNANDA PESSOA DIRETA"
    assert by_phone["5511977771111"]["organization_person_id"] is None

    assert by_phone["5511977772222"]["person_id"] is None
    assert by_phone["5511977772222"]["organization_person_id"] == org_id
    assert by_phone["5511977772222"]["organization_person_name"] == "CONSTRUTORA ALFA LTDA"

    assert by_phone["5511977773333"]["person_id"] is None
    assert by_phone["5511977773333"]["organization_person_id"] is None
    assert by_phone["5511977773333"]["organization_person_name"] is None
