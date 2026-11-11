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
    assert f"auto_cadastro={invite_token}" in invite_data["registration_path"]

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
            "doc_num": "987.654.321-09",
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


