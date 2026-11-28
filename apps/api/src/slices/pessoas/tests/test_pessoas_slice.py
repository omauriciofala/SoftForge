import uuid

import pytest
from httpx import AsyncClient

from src.slices.pessoas.service import infer_person_type, normalize_digits


def test_pessoas_document_normalization_and_person_type_inference() -> None:
    assert normalize_digits("123.456.789-01") == "12345678901"
    assert normalize_digits("12.345.678/0001-99") == "12345678000199"
    assert infer_person_type("123.456.789-01") == "PF"
    assert infer_person_type("12.345.678/0001-99") == "PJ"
    assert infer_person_type("", "PJ") == "PJ"
    assert infer_person_type(None, None) == "ND"


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"pessoas_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Pessoas Tester"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Pessoas"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_pessoas_bootstrap_crud_and_groups_endpoints(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Bootstrap (seeds default groups + syncs workspace Owner as PessoasPerson with is_user=True)
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot_data = boot_resp.json()
    assert len(boot_data["groups"]) >= 2
    assert boot_data["kpis"]["total_active"] == 1
    assert boot_data["kpis"]["users_count"] == 1
    owner_person = boot_data["persons"][0]
    assert owner_person["is_user"] is True
    assert owner_person["workspace_role"] == "owner"

    # Proteção do Proprietário (Owner): não pode enviar para lixeira nem bloquear
    owner_trash_attempt = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person['id']}?permanent=false",
        headers=headers,
    )
    assert owner_trash_attempt.status_code == 400

    owner_block_attempt = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person['id']}",
        headers=headers,
        json={"status": "blocked"},
    )
    assert owner_block_attempt.status_code == 400

    # 2. Create PF Person (Cliente)
    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Maria Oliveira",
            "person_type": "PF",
            "doc_num": "123.456.789-01",
            "ct_main_email": "maria@exemplo.com.br",
            "ct_mobile_phone": "11999998888",
            "addr_city": "São Paulo",
            "addr_state": "SP",
            "is_customer": True,
        },
    )
    assert create_resp.status_code == 200
    person = create_resp.json()
    person_id = person["id"]
    assert person["name"] == "Maria Oliveira"
    assert person["person_type"] == "PF"
    assert person["is_customer"] is True

    # 3. List by role=customer
    list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=customer",
        headers=headers,
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    # 4. Soft-delete (Trash) & Restore
    trash_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}?permanent=false",
        headers=headers,
    )
    assert trash_resp.status_code == 200

    restore_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/restore",
        headers=headers,
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["is_trashed"] is False

    # 5. Public Self-Registration (Auto-Cadastro 24h + Single-Use)
    invite_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/invites",
        headers=headers,
        json={"default_role": "customer"},
    )
    assert invite_resp.status_code == 200
    invite_data = invite_resp.json()
    invite_token = invite_data["token"]
    assert invite_data["registration_path"] == f"/auto-cadastro/{invite_token}"

    # Public GET without auth header
    pub_info_resp = await client.get(f"/api/v1/pessoas/auto-cadastro/{invite_token}")
    assert pub_info_resp.status_code == 200
    pub_info = pub_info_resp.json()
    assert pub_info["workspace_name"] == "Workspace Pessoas"
    assert pub_info["default_role"] == "customer"

    # Public POST without auth header
    pub_submit_resp = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{invite_token}",
        json={
            "name": "Carlos Auto Cadastro",
            "doc_num": "987.654.321-00",
            "person_type": "PF",
            "ct_main_email": "carlos@autocadastro.com.br",
            "ct_mobile_phone": "(31) 98888-7777",
            "addr_postcode": "30140-071",
            "addr_city": "Belo Horizonte",
            "addr_state": "MG",
        },
    )
    assert pub_submit_resp.status_code == 200
    pub_submit = pub_submit_resp.json()
    assert pub_submit["status"] == "registered"
    assert pub_submit["name"] == "Carlos Auto Cadastro"

    # Single-use: subsequent GET or POST with same token returns 410 Gone
    pub_second_resp = await client.get(f"/api/v1/pessoas/auto-cadastro/{invite_token}")
    assert pub_second_resp.status_code == 410


@pytest.mark.asyncio
async def test_get_person_by_id_tenant_isolation_and_contact_sync(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Criar Pessoa no workspace 1
    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "EMPRESA ALFA LTDA",
            "profile_name": "Alfa Comercial",
            "person_type": "PJ",
            "doc_num": "11.222.333/0001-81",
            "ct_main_email": "contato@alfa.com.br",
            "is_customer": True,
        },
    )
    assert create_resp.status_code == 200
    person_id = create_resp.json()["id"]

    # 2. GET /pessoas/items/{person_id} retorna 200 com todos os campos serializados
    get_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=headers,
    )
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == person_id
    assert data["name"] == "EMPRESA ALFA LTDA"
    assert data["profile_name"] == "Alfa Comercial"
    assert data["is_customer"] is True

    # 3. Isolamento multi-tenant e UUID inexistente
    cross_access_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=other_headers,
    )
    assert cross_access_resp.status_code == 403

    cross_ws_resp = await client.get(
        f"/api/v1/workspaces/{other_ws_id}/pessoas/items/{person_id}",
        headers=other_headers,
    )
    assert cross_ws_resp.status_code == 404

    missing_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{uuid.uuid4()}",
        headers=headers,
    )
    assert missing_resp.status_code == 404

    # 4. Vincula a um contato do Conversa (se a fatia estiver instalada) e valida sync bidirecional no PUT
    inbound_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        headers=headers,
        json={
            "channel": "whatsapp",
            "wa_identity": "5511988887777@s.whatsapp.net",
            "phone": "5511988887777",
            "profile_name": "Alfa Zap",
            "body": "Olá!",
            "external_id": f"IN_SYNC_{uuid.uuid4().hex[:6]}",
        },
    )
    if inbound_resp.status_code in (200, 201):
        contacts_resp = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
            headers=headers,
        )
        assert contacts_resp.status_code == 200
        contact_id = contacts_resp.json()[0]["id"]

        link_resp = await client.patch(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
            headers=headers,
            json={"person_id": person_id},
        )
        assert link_resp.status_code == 200

        upd_resp = await client.put(
            f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
            headers=headers,
            json={
                "name": "EMPRESA ALFA S.A.",
                "profile_name": "Alfa Atendimento",
            },
        )
        assert upd_resp.status_code == 200

        contact_after = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
            headers=headers,
        )
        assert contact_after.status_code == 200
        assert contact_after.json()["name"] == "Alfa Atendimento"
        assert contact_after.json()["person_name"] == "EMPRESA ALFA S.A."


@pytest.mark.asyncio
async def test_pessoas_my_address_self_service_rbac_and_tenant_isolation(
    client: AsyncClient,
) -> None:
    workspace_id, owner_headers = await _setup_workspace(client)
    other_ws_id, _ = await _setup_workspace(client)

    # 1. Owner consulta /me/address (auto-vínculo garante Pessoa) e atualiza endereço
    my_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=owner_headers,
    )
    assert my_get.status_code == 200, my_get.text
    my_data = my_get.json()
    assert my_data["can_open_in_pessoas"] is True
    owner_person_id = my_data["person_id"]

    my_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=owner_headers,
        json={
            "addr_postcode": "30140-071",
            "addr_street": "Av. Brasil",
            "addr_number": "1000",
            "addr_complement": "Sala 402",
            "addr_neighborhood": "Funcionários",
            "addr_city": "Belo Horizonte",
            "addr_state": "mg",
            "addr_ibge_code": "3106200",
        },
    )
    assert my_patch.status_code == 200, my_patch.text
    patched = my_patch.json()
    assert patched["addr_postcode"] == "30140-071"
    assert patched["addr_street"] == "Av. Brasil"
    assert patched["addr_state"] == "MG"
    assert patched["addr_ibge_code"] == "3106200"

    # Confirma que o mesmo registro PessoasPerson em /pessoas/items/{id} recebeu o endereço
    item_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person_id}",
        headers=owner_headers,
    )
    assert item_res.status_code == 200
    assert item_res.json()["addr_street"] == "Av. Brasil"
    assert item_res.json()["addr_city"] == "Belo Horizonte"
    assert item_res.json()["addr_state"] == "MG"

    # 2. Adiciona membro VIEWER: bloqueado em PUT /pessoas/items/{id}, liberado em /me/address
    viewer_email = f"viewer_{uuid.uuid4().hex[:8]}@softforge.dev"
    add_mem = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": viewer_email,
            "role": "viewer",
            "person_name": "Viewer Self Service",
            "initial_password": "ViewerPassword123!",
        },
    )
    assert add_mem.status_code in (200, 201), add_mem.text

    viewer_login = await client.post(
        "/api/v1/auth/login",
        json={"email": viewer_email, "password": "ViewerPassword123!"},
    )
    assert viewer_login.status_code == 200
    viewer_headers = {"Authorization": f"Bearer {viewer_login.json()['access_token']}"}

    v_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_get.status_code == 200
    viewer_person_id = v_get.json()["person_id"]
    assert viewer_person_id != owner_person_id
    assert v_get.json()["can_open_in_pessoas"] is True

    forbidden_put = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{viewer_person_id}",
        headers=viewer_headers,
        json={"addr_city": "Tentativa Indevida"},
    )
    assert forbidden_put.status_code == 403

    v_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
        json={
            "addr_postcode": "01310-100",
            "addr_street": "Av. Paulista",
            "addr_number": "1578",
            "addr_city": "São Paulo",
            "addr_state": "SP",
        },
    )
    assert v_patch.status_code == 200
    assert v_patch.json()["addr_city"] == "São Paulo"

    # 3. can_open_in_pessoas reflete permissão de leitura e ativação de pessoas_todas
    disable_slice = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/pessoas_todas/settings",
        headers=owner_headers,
        json={"is_enabled": False},
    )
    assert disable_slice.status_code == 200
    v_disabled = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_disabled.status_code == 200
    assert v_disabled.json()["can_open_in_pessoas"] is False

    hide_viewer_view = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/pessoas_todas/settings",
        headers=owner_headers,
        json={
            "is_enabled": True,
            "role_permissions": {
                "viewer": {
                    "view": False,
                    "create": False,
                    "edit": False,
                    "delete": False,
                    "manage": False,
                }
            },
        },
    )
    assert hide_viewer_view.status_code == 200
    v_hidden = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_hidden.json()["can_open_in_pessoas"] is False

    # 4. Isolamento multi-tenant: owner adiciona workspace B com o mesmo usuário
    ws_b = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Secundário B"},
        headers=owner_headers,
    )
    assert ws_b.status_code == 201
    ws_b_id = ws_b.json()["id"]
    b_get = await client.get(
        f"/api/v1/workspaces/{ws_b_id}/pessoas/me/address",
        headers=owner_headers,
    )
    assert b_get.status_code == 200
    assert b_get.json()["person_id"] != owner_person_id
    assert b_get.json()["addr_street"] is None
    assert other_ws_id != ws_b_id


@pytest.mark.asyncio
async def test_pessoas_slug_generation_rename_and_lookup_by_slug_or_uuid(
    client: AsyncClient,
) -> None:
    """Valida geração única de slug, lookup via UUID ou slug em GET /items/{ref} e rename."""
    workspace_id, headers = await _setup_workspace(client)

    p1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "João da Silva Serviços", "person_type": "PF"},
        headers=headers,
    )
    assert p1_resp.status_code == 200
    p1 = p1_resp.json()
    assert p1["slug"] == "joao-da-silva-servicos"

    p2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "João da Silva Serviços", "person_type": "PF"},
        headers=headers,
    )
    assert p2_resp.status_code == 200
    assert p2_resp.json()["slug"] == "joao-da-silva-servicos-2"

    by_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['slug']}",
        headers=headers,
    )
    assert by_slug.status_code == 200
    assert by_slug.json()["id"] == p1["id"]
    assert by_slug.json()["slug"] == "joao-da-silva-servicos"

    by_uuid = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['id']}",
        headers=headers,
    )
    assert by_uuid.status_code == 200
    assert by_uuid.json()["slug"] == "joao-da-silva-servicos"

    renamed = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['id']}",
        json={"name": "Maria Clara Tecnologia"},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["slug"] == "maria-clara-tecnologia"

    old_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/joao-da-silva-servicos",
        headers=headers,
    )
    assert old_res.status_code == 404

    new_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/maria-clara-tecnologia",
        headers=headers,
    )
    assert new_res.status_code == 200
    assert new_res.json()["id"] == p1["id"]




