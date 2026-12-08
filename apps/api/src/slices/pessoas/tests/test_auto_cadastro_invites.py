import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient, prefix: str = "inv") -> tuple[str, dict[str, str]]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Invite Tester"},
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
async def test_auto_cadastro_multi_roles_revoke_409_conversa_link_and_isolation(
    client: AsyncClient,
) -> None:
    """Valida papéis múltiplos, validade configurável, listagem/revogação, 409 sem vazamento e vínculo Conversa 1:1."""
    ws1_id, h1 = await _setup_workspace(client, "ws1inv")
    ws2_id, h2 = await _setup_workspace(client, "ws2inv")

    # 1. Criar contato no Conversa em ws1 ainda sem vínculo e gerar link 48h + 2 papéis
    ct_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/conversa/contacts",
        json={
            "name": "5531988887777",
            "phone": "5531988887777",
            "wa_identity": "5531988887777@s.whatsapp.net",
        },
        headers=h1,
    )
    assert ct_res.status_code == 201
    contact_id = ct_res.json()["id"]

    inv_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/pessoas/invites",
        json={
            "roles": ["customer", "supplier"],
            "expires_in_hours": 48,
            "conversa_contact_id": contact_id,
            "note": "Envio pelo WhatsApp",
        },
        headers=h1,
    )
    assert inv_res.status_code == 200
    inv = inv_res.json()
    assert inv["roles"] == ["customer", "supplier"]
    assert inv["status"] == "pending"
    assert inv["invite_mode"] == "basic_person"
    assert inv["conversa_contact_id"] == contact_id
    assert inv["registration_path"] == f"/c/{inv['token']}"
    assert len(inv["token"]) == 10

    # 2. Listagem mostra convite em ws1 e mantém isolamento em ws2
    list_ws1 = await client.get(f"/api/v1/workspaces/{ws1_id}/pessoas/invites", headers=h1)
    assert list_ws1.status_code == 200
    assert len(list_ws1.json()) == 1
    assert list_ws1.json()[0]["note"] == "Envio pelo WhatsApp"

    list_ws2 = await client.get(f"/api/v1/workspaces/{ws2_id}/pessoas/invites", headers=h2)
    assert list_ws2.status_code == 200
    assert list_ws2.json() == []

    # Revogar em ws2 um convite de ws1 retorna 404
    rev_wrong = await client.post(
        f"/api/v1/workspaces/{ws2_id}/pessoas/invites/{inv['id']}/revoke",
        headers=h2,
    )
    assert rev_wrong.status_code == 404

    # 3. GET público traz papéis e prefill seguro (telefone preenchido, nome placeholder omitido)
    pub_info = await client.get(f"/api/v1/pessoas/auto-cadastro/{inv['token']}")
    assert pub_info.status_code == 200
    info = pub_info.json()
    assert info["roles"] == ["customer", "supplier"]
    assert info["invite_mode"] == "basic_person"
    assert info["prefill_phone"] == "5531988887777"
    assert info["prefill_name"] is None

    # 4. Validação 422 (DV inválido e e-mail ausente/inválido)
    bad_dv = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{inv['token']}",
        json={
            "name": "Teste DV",
            "doc_num": "12345678900",
            "ct_main_email": "teste@exemplo.com",
        },
    )
    assert bad_dv.status_code == 422

    bad_email = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{inv['token']}",
        json={
            "name": "Teste Sem Email",
            "doc_num": "52998224725",
            "ct_main_email": "invalido",
        },
    )
    assert bad_email.status_code == 422

    # 5. Duplicidade estrita 409 sem vazar dados e sem consumir o link
    existing_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/pessoas/items",
        json={
            "name": "PESSOA SIGILOSA EXISTENTE",
            "person_type": "PF",
            "doc_num": "52998224725",
        },
        headers=h1,
    )
    assert existing_res.status_code in (200, 201)

    dup_resp = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{inv['token']}",
        json={
            "name": "Tentativa Duplicada",
            "doc_num": "529.982.247-25",
            "ct_main_email": "dup@exemplo.com",
        },
    )
    assert dup_resp.status_code == 409
    assert "PESSOA SIGILOSA EXISTENTE" not in dup_resp.text

    # Link segue válido e aceita CPF inédito, ativando ambos papéis + vínculo Conversa 1:1
    ok_resp = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{inv['token']}",
        json={
            "name": "ANA LUCIA CONSTRUTORA",
            "profile_name": "Ana Lucia",
            "doc_num": "11.222.333/0001-81",
            "ct_main_email": "ana@construtora.com.br",
            "ct_whatsapp_phone": "5531988887777",
        },
    )
    assert ok_resp.status_code == 200
    created_id = ok_resp.json()["person_id"]

    # Confirmar Pessoa criada com ambos papéis e contato vinculado 1:1
    p_detail = await client.get(
        f"/api/v1/workspaces/{ws1_id}/pessoas/items/{created_id}",
        headers=h1,
    )
    assert p_detail.status_code == 200
    p_json = p_detail.json()
    assert p_json["is_customer"] is True
    assert p_json["is_supplier"] is True
    assert p_json["is_contact"] is True
    assert p_json["whatsapp_contact_id"] == contact_id

    c_detail = await client.get(
        f"/api/v1/workspaces/{ws1_id}/conversa/contacts/{contact_id}",
        headers=h1,
    )
    assert c_detail.status_code == 200
    assert c_detail.json()["person_id"] == created_id
    assert c_detail.json()["name"] == "ANA LUCIA"

    # Link de uso único expirado imediatamente -> 410 na 2ª tentativa e 409 ao tentar revogar usado
    second_try = await client.get(f"/api/v1/pessoas/auto-cadastro/{inv['token']}")
    assert second_try.status_code == 410

    rev_used = await client.post(
        f"/api/v1/workspaces/{ws1_id}/pessoas/invites/{inv['id']}/revoke",
        headers=h1,
    )
    assert rev_used.status_code == 409

    # 6. Criar novo link 7 dias (168h) e revogá-lo -> bloqueia uso público com 410
    inv2_res = await client.post(
        f"/api/v1/workspaces/{ws1_id}/pessoas/invites",
        json={"roles": ["employee"], "expires_in_hours": 168},
        headers=h1,
    )
    assert inv2_res.status_code == 200
    inv2 = inv2_res.json()
    assert inv2["roles"] == ["employee"]

    rev_ok = await client.post(
        f"/api/v1/workspaces/{ws1_id}/pessoas/invites/{inv2['id']}/revoke",
        headers=h1,
    )
    assert rev_ok.status_code == 200
    assert rev_ok.json()["status"] == "revoked"

    pub_revoked = await client.get(f"/api/v1/pessoas/auto-cadastro/{inv2['token']}")
    assert pub_revoked.status_code == 410


@pytest.mark.asyncio
async def test_auto_link_by_br_phone_on_person_save_and_public_registration_without_stealing(
    client: AsyncClient,
) -> None:
    """Auto-vincula contato livre por equivalência BR (55 + 9º dígito) sem roubar vínculo existente."""
    ws_id, headers = await _setup_workspace(client, "autolink")

    # 1. Contato livre com formato 9990107001 (sem 55 e sem 9º dígito)
    free_ct = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "559990107001",
            "phone": "9990107001",
            "wa_identity": "9990107001@s.whatsapp.net",
        },
        headers=headers,
    )
    assert free_ct.status_code == 201
    free_ct_id = free_ct.json()["id"]

    # Criar Pessoa com telefone equivalente 5599990107001 -> auto-vincula 1:1 e normaliza ct_whatsapp_phone
    p1_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Joana Auto Link",
            "person_type": "PF",
            "doc_num": "52998224725",
            "ct_whatsapp_phone": "5599990107001",
        },
        headers=headers,
    )
    assert p1_res.status_code in (200, 201), p1_res.text
    p1 = p1_res.json()
    assert p1["whatsapp_contact_id"] == free_ct_id
    assert p1["is_contact"] is True

    # 2. Tentar cadastrar outra Pessoa com telefone equivalente NÃO rouba o contato já vinculado
    p2_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Segunda Pessoa Nao Rouba",
            "person_type": "PF",
            "doc_num": "39053344705",
            "ct_whatsapp_phone": "99990107001",
        },
        headers=headers,
    )
    assert p2_res.status_code in (200, 201), p2_res.text
    assert p2_res.json()["whatsapp_contact_id"] is None

    # 3. Outro contato livre ligado via Auto-Cadastro sem conversa_contact_id (match por telefone BR)
    free_ct2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Contato Sem Vinculo 2",
            "phone": "5531988881234",
            "wa_identity": "5531988881234@s.whatsapp.net",
        },
        headers=headers,
    )
    assert free_ct2.status_code == 201
    free_ct2_id = free_ct2.json()["id"]

    inv_gen = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/invites",
        json={"roles": ["customer"], "expires_in_hours": 24},
        headers=headers,
    )
    assert inv_gen.status_code == 200
    tok = inv_gen.json()["token"]
    assert len(tok) == 10
    assert inv_gen.json()["registration_path"] == f"/c/{tok}"

    pub_submit = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{tok}",
        json={
            "name": "Lucas Auto Cadastro Telefone",
            "doc_num": "11222333000181",
            "person_type": "PJ",
            "ct_main_email": "lucas@empresa.com.br",
            "ct_whatsapp_phone": "3188881234",
        },
    )
    assert pub_submit.status_code in (200, 201), pub_submit.text
    p_pub = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/pessoas/items/{pub_submit.json()['person_id']}",
            headers=headers,
        )
    ).json()
    assert p_pub["whatsapp_contact_id"] == free_ct2_id
