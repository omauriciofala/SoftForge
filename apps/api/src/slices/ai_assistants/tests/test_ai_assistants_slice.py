"""Testes automatizados da fatia `ai_assistants` (Assistentes + Biblioteca de Prompts)."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_prompts_and_assistants_crud_rbac_and_variables(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Ao listar assistentes inicialmente, deve criar o Assistente SoftForge padrão
    asst_init = await client.get(f"/api/v1/workspaces/{ws_id}/ai-assistants", headers=auth_headers)
    assert asst_init.status_code == 200
    items = asst_init.json()
    assert len(items) == 1
    assert items[0]["name"] == "Assistente SoftForge"
    assert items[0]["is_default"] is True

    # 2. Criar template de prompt com variáveis {{cliente}} e {{objetivo}}
    tpl_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-prompts",
        headers=auth_headers,
        json={
            "name": "Resumo Executivo",
            "category": "negocio",
            "description": "Gera resumo para cliente",
            "content": "Analise {{objetivo}} para o cliente {{cliente}} considerando {{objetivo}}.",
            "tags_json": ["executivo", "vendas"],
        },
    )
    assert tpl_res.status_code == 201
    tpl = tpl_res.json()
    assert tpl["variables_json"] == ["objetivo", "cliente"]
    assert tpl["version"] == 1

    # 3. Renderizar template
    render_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-prompts/{tpl['id']}/render",
        headers=auth_headers,
        json={"variables": {"cliente": "Acme", "objetivo": "migração ERP"}},
    )
    assert render_res.status_code == 200
    assert render_res.json()["rendered_content"] == "Analise migração ERP para o cliente Acme considerando migração ERP."
    assert render_res.json()["missing_variables"] == []

    # 4. Criar Assistente especializado vinculado ao template e defini-lo como padrão
    conn_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "OpenRouter Demo",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-or-9999",
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    new_asst = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Arquiteto SoftForge",
            "description": "Especialista em Vertical Slices",
            "system_prompt": "Responda como arquiteto de software.",
            "prompt_template_id": tpl["id"],
            "provider_connection_id": conn_id,
            "model_override": "anthropic/claude-3.5-sonnet",
            "temperature": 0.3,
            "rag_enabled": True,
            "is_default": True,
        },
    )
    assert new_asst.status_code == 201
    asst_data = new_asst.json()
    assert asst_data["is_default"] is True
    assert asst_data["model_override"] == "anthropic/claude-3.5-sonnet"

    # Antigo padrão não deve mais ser default
    asst_all = (await client.get(f"/api/v1/workspaces/{ws_id}/ai-assistants", headers=auth_headers)).json()
    defaults = [a for a in asst_all if a["is_default"]]
    assert len(defaults) == 1
    assert defaults[0]["id"] == asst_data["id"]

    # 5. Isolamento multi-tenant + RBAC member não cria assistente
    email2 = f"mem_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email2, "password": "Password123!", "full_name": "Member"},
    )
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": email2, "password": "Password123!"},
    )
    headers2 = {"Authorization": f"Bearer {login2.json()['access_token']}"}
    await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=auth_headers,
        json={"email": email2, "role": "member"},
    )
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/ai-assistants", headers=headers2)
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-assistants",
            headers=headers2,
            json={"name": "Invasor", "system_prompt": "x"},
        )
    ).status_code == 403
