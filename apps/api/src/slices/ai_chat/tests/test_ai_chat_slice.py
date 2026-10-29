import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_ai_chat_hybrid_settings_and_conversation_flow(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Inicialmente sem conexão configurada
    res_init = await client.get(f"/api/v1/workspaces/{ws_id}/ai-chat/settings", headers=auth_headers)
    assert res_init.status_code == 200
    assert res_init.json()["active_source"] == "unconfigured"

    # 2. Configura conexão Global do Workspace (usando chave determinística sk-demo-*)
    res_ws_cfg = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings/workspace",
        headers=auth_headers,
        json={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key": "sk-demo-workspace-key-1234",
            "system_prompt": "Assistente corporativo SoftForge",
            "temperature": 0.5,
            "is_active": True,
        },
    )
    assert res_ws_cfg.status_code == 200
    ws_data = res_ws_cfg.json()
    assert ws_data["active_source"] == "workspace_global"
    assert ws_data["effective_provider"] == "openai"
    assert ws_data["effective_model"] == "gpt-4o-mini"
    assert ws_data["workspace_config"]["api_key_masked"] == "sk-d••••••••1234"

    # 3. Testa a conexão usando a chave já salva no Workspace
    res_test = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/test-connection",
        headers=auth_headers,
        json={
            "scope": "workspace",
            "provider": "openai",
            "model": "gpt-4o-mini",
        },
    )
    assert res_test.status_code == 200
    assert res_test.json()["ok"] is True

    # 4. Configura Override Pessoal do Usuário (que deve ter precedência sobre o Global)
    res_user_cfg = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings/me",
        headers=auth_headers,
        json={
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "api_key": "sk-demo-user-override-9876",
            "temperature": 0.4,
            "is_active": True,
        },
    )
    assert res_user_cfg.status_code == 200
    u_data = res_user_cfg.json()
    assert u_data["active_source"] == "user_override"
    assert u_data["effective_provider"] == "gemini"
    assert u_data["effective_model"] == "gemini-2.5-flash"

    # 5. Cria nova conversa e envia mensagem
    res_conv = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
        json={"title": "Nova Conversa"},
    )
    assert res_conv.status_code == 201
    conv_id = res_conv.json()["id"]

    res_msg = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{conv_id}/messages",
        headers=auth_headers,
        json={
            "content": "Resuma as prioridades do dia para o time de engenharia",
            "use_knowledge_rag": False,
        },
    )
    assert res_msg.status_code == 200
    msg_data = res_msg.json()
    assert msg_data["active_source"] == "user_override"
    assert msg_data["user_message"]["role"] == "user"
    assert msg_data["assistant_message"]["role"] == "assistant"
    assert "GEMINI" in msg_data["assistant_message"]["content"]
    # Título deve ter sido atualizado automaticamente a partir da 1ª mensagem
    assert msg_data["conversation"]["title"].startswith("Resuma as prioridades")

    # 6. Remove override pessoal e confirma retorno ao padrão Global do Workspace
    res_clear = await client.delete(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings/me",
        headers=auth_headers,
    )
    assert res_clear.status_code == 200
    assert res_clear.json()["active_source"] == "workspace_global"
    assert res_clear.json()["effective_provider"] == "openai"
