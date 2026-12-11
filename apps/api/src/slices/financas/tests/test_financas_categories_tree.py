import uuid

import pytest
from httpx import AsyncClient


async def _create_workspace_headers(client: AsyncClient) -> tuple[str, dict[str, str]]:
    email = f"fin_tree_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Fin Tree User"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"WS Tree {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_financas_seed_starts_with_3_levels_hierarchy(client: AsyncClient) -> None:
    """Novo workspace deve nascer com plano de contas hierárquico em 3 níveis."""
    ws_id, headers = await _create_workspace_headers(client)

    res = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    assert res.status_code == 200
    rows = res.json()
    by_code = {r["code"]: r for r in rows}

    assert "2.2" in by_code
    assert by_code["2.2"]["level"] == 1
    assert by_code["2.2"]["is_leaf"] is False
    assert by_code["2.2"]["can_receive_entries"] is False

    assert "2.2.01" in by_code
    assert by_code["2.2.01"]["level"] == 2
    assert by_code["2.2.01"]["parent_id"] == by_code["2.2"]["id"]
    assert by_code["2.2.01"]["is_leaf"] is False

    assert "2.2.01.01" in by_code
    assert by_code["2.2.01.01"]["level"] == 3
    assert by_code["2.2.01.01"]["parent_id"] == by_code["2.2.01"]["id"]
    assert by_code["2.2.01.01"]["is_leaf"] is True
    assert by_code["2.2.01.01"]["can_receive_entries"] is True
    assert "›" in by_code["2.2.01.01"]["full_path"]

    # Ordenação natural: 2.2 antes de 2.10 mesmo após criar 2.10
    r210 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={"code": "2.10", "name": "OUTRAS DESPESAS", "category_type": "expense"},
        headers=headers,
    )
    assert r210.status_code == 200

    res2 = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    codes = [r["code"] for r in res2.json()]
    assert codes.index("2.2") < codes.index("2.10")


@pytest.mark.asyncio
async def test_financas_category_hierarchy_guards_depth_cycle_dup_and_type(
    client: AsyncClient,
) -> None:
    """Valida limite de 3 níveis, código único, anti-ciclo e consistência de natureza."""
    ws_id, headers = await _create_workspace_headers(client)

    base = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    by_code = {r["code"]: r for r in base.json()}

    # 1. Bloqueio de nível 4 (filho de folha nível 3)
    lvl4 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={
            "code": "2.2.01.01.01",
            "name": "Nivel 4 Proibido",
            "category_type": "expense",
            "parent_id": by_code["2.2.01.01"]["id"],
        },
        headers=headers,
    )
    assert lvl4.status_code == 400
    assert "3 níveis" in lvl4.json()["detail"]

    # 2. Bloqueio de código duplicado (case-insensitive)
    dup = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={
            "code": "2.2.01.01",
            "name": "Codigo Duplicado",
            "category_type": "expense",
            "parent_id": by_code["2.2.01"]["id"],
        },
        headers=headers,
    )
    assert dup.status_code == 400

    # 3. Bloqueio de natureza divergente do pai
    diff_type = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={
            "code": "1.99.01",
            "name": "Receita em Despesa",
            "category_type": "income",
            "parent_id": by_code["2.2.01"]["id"],
        },
        headers=headers,
    )
    assert diff_type.status_code == 400

    # 4. Bloqueio de ciclo ao tentar mover Grupo (2.2) para dentro de seu Subgrupo (2.2.01)
    cycle = await client.patch(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{by_code['2.2']['id']}",
        json={"parent_id": by_code["2.2.01"]["id"]},
        headers=headers,
    )
    assert cycle.status_code == 400
    assert "ciclo" in cycle.json()["detail"].lower()

    # 5. Bloqueio de mover subárvore com altura 2 (Grupo 2.2) para dentro de Subgrupo nível 2 (2.3.01 -> ficaria 4 níveis)
    sub_move = await client.patch(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{by_code['2.2.01']['id']}",
        json={"parent_id": by_code["2.3.01"]["id"]},
        headers=headers,
    )
    assert sub_move.status_code == 400


@pytest.mark.asyncio
async def test_financas_leaf_only_entries_consolidation_search_filter_and_delete_guards(
    client: AsyncClient,
) -> None:
    """Valida bloqueio de lançamento em pai, consolidação bottom-up, expansão por pai, busca com ancestrais e exclusão."""
    ws_id, headers = await _create_workspace_headers(client)

    res = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    by_code = {r["code"]: r for r in res.json()}
    grupo_id = by_code["2.2"]["id"]
    subgrupo_id = by_code["2.2.01"]["id"]
    folha_id = by_code["2.2.01.01"]["id"]

    # 1. Rejeita lançamento direto em categoria sintética (Grupo e Subgrupo)
    for synth_id in (grupo_id, subgrupo_id):
        bad_entry = await client.post(
            f"/api/v1/workspaces/{ws_id}/financas/entries",
            json={
                "entry_type": "payable",
                "description": "Tentativa em grupo",
                "category_id": synth_id,
                "due_date": "2026-12-15",
                "original_amount": 500.0,
            },
            headers=headers,
        )
        assert bad_entry.status_code == 400
        assert "folha" in bad_entry.json()["detail"].lower()

    # 2. Cria lançamento válido em folha nível 3
    ok_entry = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Folha Dezembro",
            "category_id": folha_id,
            "due_date": "2026-12-15",
            "original_amount": 1250.5,
        },
        headers=headers,
    )
    assert ok_entry.status_code == 200

    # 3. Bloqueia criar subcategoria sob folha que já possui lançamento
    child_under_used = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={
            "code": "2.9.01",
            "name": "Nova Folha",
            "category_type": "expense",
            "parent_id": by_code["2.1"]["id"],
        },
        headers=headers,
    )
    assert child_under_used.status_code == 200
    # Tentar criar filho sob a folha '2.2.01.01' falhará também (por nível 4 e/ou lançamento); testa folha nível 2 com lançamento
    folha_n2 = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/financas/categories",
            json={
                "code": "2.9",
                "name": "PROJETO ISOLADO",
                "category_type": "expense",
            },
            headers=headers,
        )
    ).json()
    entry_n2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Despesa Nivel 1 Folha",
            "category_id": folha_n2["id"],
            "due_date": "2026-12-16",
            "original_amount": 300.0,
        },
        headers=headers,
    )
    assert entry_n2.status_code == 200
    child_under_entry = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={
            "code": "2.9.02",
            "name": "Sub sob folha usada",
            "category_type": "expense",
            "parent_id": folha_n2["id"],
        },
        headers=headers,
    )
    assert child_under_entry.status_code == 400
    assert "lançamento" in child_under_entry.json()["detail"].lower()

    # 4. Consolidação nos pais (2.2.01 e 2.2)
    after = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    by_code_after = {r["code"]: r for r in after.json()}
    assert by_code_after["2.2.01.01"]["entries_count"] == 1
    assert by_code_after["2.2.01.01"]["consolidated_entries_count"] == 1
    assert by_code_after["2.2.01.01"]["consolidated_total_amount"] == 1250.5
    assert by_code_after["2.2.01"]["entries_count"] == 0
    assert by_code_after["2.2.01"]["consolidated_entries_count"] == 1
    assert by_code_after["2.2.01"]["consolidated_total_amount"] == 1250.5
    assert by_code_after["2.2"]["consolidated_entries_count"] == 1
    assert by_code_after["2.2"]["consolidated_total_amount"] == 1250.5

    # 5. Filtro por Grupo Pai (2.2) em GET /financas/entries expande para descendentes
    ent_by_group = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        params={"entry_type": "payable", "period": "2026-12", "category_id": grupo_id},
        headers=headers,
    )
    assert ent_by_group.status_code == 200
    descs = [r["description"] for r in ent_by_group.json()["rows"]]
    assert "Folha Dezembro" in descs
    assert "Despesa Nivel 1 Folha" not in descs

    # 6. Busca q= preserva ancestrais da categoria encontrada
    search_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        params={"q": "13º Salário"},
        headers=headers,
    )
    assert search_res.status_code == 200
    found_codes = {r["code"] for r in search_res.json()}
    assert {"2.2", "2.2.01", "2.2.01.03"}.issubset(found_codes)

    # 7. Bloqueia exclusão de pai com filhos e de folha com lançamento; permite excluir folha vazia
    del_parent = await client.delete(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{subgrupo_id}",
        headers=headers,
    )
    assert del_parent.status_code == 400

    del_used = await client.delete(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{folha_id}",
        headers=headers,
    )
    assert del_used.status_code == 400

    del_empty = await client.delete(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{child_under_used.json()['id']}",
        headers=headers,
    )
    assert del_empty.status_code == 200

    # Inativação (status=False) atualiza can_receive_entries para False
    inact = await client.patch(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{by_code['2.2.01.03']['id']}",
        json={"status": False},
        headers=headers,
    )
    assert inact.status_code == 200
    assert inact.json()["status"] is False
    assert inact.json()["can_receive_entries"] is False
