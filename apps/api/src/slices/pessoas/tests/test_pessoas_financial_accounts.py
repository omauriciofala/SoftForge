import uuid

import pytest
from httpx import AsyncClient


async def _register_and_login(client: AsyncClient, full_name: str) -> tuple[str, dict[str, str]]:
    email = f"fin_acc_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return email, {"Authorization": f"Bearer {token}"}


async def _setup_workspace_with_person(client: AsyncClient) -> tuple[str, dict[str, str], str]:
    _, owner_headers = await _register_and_login(client, "Owner FinAcc")
    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "WS FinAcc"},
        headers=owner_headers,
    )
    assert ws.status_code == 201
    workspace_id = ws.json()["id"]

    person = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "Cliente PIX 1:N Ltda", "person_type": "PJ", "is_customer": True},
        headers=owner_headers,
    )
    assert person.status_code == 200
    return workspace_id, owner_headers, person.json()["id"]


@pytest.mark.asyncio
async def test_pessoas_financial_accounts_crud_default_rbac_and_isolation(client: AsyncClient) -> None:
    workspace_id, owner_headers, person_id = await _setup_workspace_with_person(client)

    # 1. Validação: rejeita criação sem pix_key e sem banco+conta
    invalid = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        json={"label": "Vazia"},
        headers=owner_headers,
    )
    assert invalid.status_code == 422

    # 2. Cria 1ª conta (auto-promovida a Principal)
    acc1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        json={
            "label": "PIX CNPJ",
            "pix_key_type": "cnpj",
            "pix_key": "12.345.678/0001-99",
            "is_default": False,
        },
        headers=owner_headers,
    )
    assert acc1_resp.status_code == 200
    acc1 = acc1_resp.json()
    assert acc1["is_default"] is True
    assert acc1["pix_key"] == "12.345.678/0001-99"

    # 3. Cria 2ª conta como is_default=True -> desmarca a 1ª
    acc2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        json={
            "label": "Conta Itaú",
            "bank_code": "341",
            "bank_name": "Itaú Unibanco",
            "agency": "1234",
            "account_number": "56789-0",
            "account_type": "checking",
            "holder_name": "Cliente PIX 1:N Ltda",
            "is_default": True,
        },
        headers=owner_headers,
    )
    assert acc2_resp.status_code == 200
    acc2 = acc2_resp.json()
    assert acc2["is_default"] is True

    listed = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        headers=owner_headers,
    )
    assert listed.status_code == 200
    rows = listed.json()
    assert len(rows) == 2
    assert rows[0]["id"] == acc2["id"]
    assert rows[0]["is_default"] is True
    assert rows[1]["id"] == acc1["id"]
    assert rows[1]["is_default"] is False

    # 4. PATCH promovendo acc1 de volta a Principal
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts/{acc1['id']}",
        json={"is_default": True, "notes": "Preferencial para cobrança"},
        headers=owner_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_default"] is True
    assert patch_resp.json()["notes"] == "Preferencial para cobrança"

    # 5. Exclui acc1 (que era Principal) -> promove acc2 automaticamente
    del_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts/{acc1['id']}",
        headers=owner_headers,
    )
    assert del_resp.status_code == 200

    listed_after_del = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        headers=owner_headers,
    )
    assert listed_after_del.status_code == 200
    assert len(listed_after_del.json()) == 1
    assert listed_after_del.json()[0]["id"] == acc2["id"]
    assert listed_after_del.json()[0]["is_default"] is True

    # 6. RBAC: VIEWER pode ler mas recebe 403 ao criar/editar/excluir
    viewer_email, viewer_headers = await _register_and_login(client, "Viewer FinAcc")
    add_member = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": viewer_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert add_member.status_code in (200, 201)

    viewer_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        headers=viewer_headers,
    )
    assert viewer_get.status_code == 200

    viewer_post = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/financial-accounts",
        json={"pix_key": "viewer@example.com"},
        headers=viewer_headers,
    )
    assert viewer_post.status_code == 403

    # 7. Isolamento multi-tenant
    _, other_headers = await _register_and_login(client, "Outsider FinAcc")
    other_ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Outro WS"},
        headers=other_headers,
    )
    other_ws_id = other_ws.json()["id"]
    cross_get = await client.get(
        f"/api/v1/workspaces/{other_ws_id}/pessoas/items/{person_id}/financial-accounts",
        headers=other_headers,
    )
    assert cross_get.status_code == 404
