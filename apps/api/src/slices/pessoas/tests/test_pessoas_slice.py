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
        "/api/v1/users/register",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        data={"username": unique_email, "password": "Password123!"},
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

    # 1. Bootstrap (seeds default groups Clientes & Fornecedores)
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot_data = boot_resp.json()
    assert len(boot_data["groups"]) >= 2
    assert boot_data["kpis"]["total_active"] == 0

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

