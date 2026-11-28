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
    assert [row["name"] for row in pes_list.json()] == ["Link Tester"]

    pes_boot = await client.get(
        f"/api/v1/workspaces/{ws_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert pes_boot.status_code == 200
    assert [row["name"] for row in pes_boot.json()["persons"]] == ["Link Tester"]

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
