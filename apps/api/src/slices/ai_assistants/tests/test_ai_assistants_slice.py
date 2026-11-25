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
            json={
                "name": "Invasor",
                "system_prompt": "x",
                "provider_connection_id": conn_id,
                "model_override": "openai/gpt-4o-mini",
            },
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_assistant_required_provider_model_and_interaction_scopes(
    client: AsyncClient,
    db_session,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    from src.slices.ai_assistants.service import resolve_default_assistant_for_scope

    ws_id = test_workspace["id"]
    ws_uuid = uuid.UUID(ws_id)

    conn_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "OpenRouter Scopes",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-scopes-1111",
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    # Seed inicial cria Assistente SoftForge com escopo ["ai_chat"] (e não dev_tasks)
    init_chat = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/ai-assistants?scope=ai_chat",
            headers=auth_headers,
        )
    ).json()
    assert len(init_chat) == 1
    assert init_chat[0]["name"] == "Assistente SoftForge"
    assert init_chat[0]["interaction_scopes"] == ["ai_chat"]

    init_tasks = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/ai-assistants?scope=dev_tasks",
            headers=auth_headers,
        )
    ).json()
    assert init_tasks == []

    # 1. Criação sem provider_connection_id ou model_override retorna 422
    no_provider = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Sem Provedor",
            "system_prompt": "Teste",
            "model_override": "openai/gpt-4o-mini",
        },
    )
    assert no_provider.status_code == 422

    blank_model = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Sem Modelo",
            "system_prompt": "Teste",
            "provider_connection_id": conn_id,
            "model_override": "   ",
        },
    )
    assert blank_model.status_code == 422

    # 2. Cria assistentes com escopos variados (inclusive duplicatas normalizadas)
    tasks_only = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Entrevistador Beta",
            "system_prompt": "Conduza entrevista técnica.",
            "provider_connection_id": conn_id,
            "model_override": "openai/gpt-4o-mini",
            "interaction_scopes": ["dev_tasks", "dev_tasks"],
            "is_default": False,
        },
    )
    assert tasks_only.status_code == 201, tasks_only.text
    tasks_only_data = tasks_only.json()
    assert tasks_only_data["interaction_scopes"] == ["dev_tasks"]

    both_default = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Copiloto Geral",
            "system_prompt": "Atua no Chat e em Tarefas.",
            "provider_connection_id": conn_id,
            "model_override": "anthropic/claude-3.5-sonnet",
            "interaction_scopes": ["ai_chat", "dev_tasks"],
            "is_default": True,
        },
    )
    assert both_default.status_code == 201, both_default.text
    assert both_default.json()["interaction_scopes"] == ["ai_chat", "dev_tasks"]

    # 3. Filtro ?scope=ai_chat e ?scope=dev_tasks
    chat_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/ai-assistants?scope=ai_chat",
            headers=auth_headers,
        )
    ).json()
    chat_names = {item["name"] for item in chat_list}
    assert "Assistente SoftForge" in chat_names
    assert "Copiloto Geral" in chat_names
    assert "Entrevistador Beta" not in chat_names

    tasks_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/ai-assistants?scope=dev_tasks",
            headers=auth_headers,
        )
    ).json()
    tasks_names = {item["name"] for item in tasks_list}
    assert tasks_names == {"Entrevistador Beta", "Copiloto Geral"}

    # 4. PATCH rejeita limpeza de provider_connection_id ou model_override
    null_conn = await client.patch(
        f"/api/v1/workspaces/{ws_id}/ai-assistants/{tasks_only_data['id']}",
        headers=auth_headers,
        json={"provider_connection_id": None},
    )
    assert null_conn.status_code in (400, 422)

    empty_model = await client.patch(
        f"/api/v1/workspaces/{ws_id}/ai-assistants/{tasks_only_data['id']}",
        headers=auth_headers,
        json={"model_override": ""},
    )
    assert empty_model.status_code in (400, 422)

    # 5. resolve_default_assistant_for_scope respeita is_default=True e depois ordem alfabética
    resolved_default = await resolve_default_assistant_for_scope(db_session, ws_uuid, "dev_tasks")
    assert resolved_default is not None
    assert resolved_default.name == "Copiloto Geral"

    await client.patch(
        f"/api/v1/workspaces/{ws_id}/ai-assistants/{both_default.json()['id']}",
        headers=auth_headers,
        json={"is_default": False},
    )
    db_session.expire_all()
    resolved_alpha = await resolve_default_assistant_for_scope(db_session, ws_uuid, "dev_tasks")
    assert resolved_alpha is not None
    assert resolved_alpha.name == "Copiloto Geral"  # 'C' < 'E'

    await client.patch(
        f"/api/v1/workspaces/{ws_id}/ai-assistants/{both_default.json()['id']}",
        headers=auth_headers,
        json={"is_active": False},
    )
    db_session.expire_all()
    resolved_second = await resolve_default_assistant_for_scope(db_session, ws_uuid, "dev_tasks")
    assert resolved_second is not None
    assert resolved_second.name == "Entrevistador Beta"

    await client.patch(
        f"/api/v1/workspaces/{ws_id}/ai-assistants/{tasks_only_data['id']}",
        headers=auth_headers,
        json={"interaction_scopes": ["ai_chat"]},
    )
    db_session.expire_all()
    resolved_none = await resolve_default_assistant_for_scope(db_session, ws_uuid, "dev_tasks")
    assert resolved_none is None
