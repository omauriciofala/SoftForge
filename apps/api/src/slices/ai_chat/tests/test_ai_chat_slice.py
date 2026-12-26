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


@pytest.mark.asyncio
async def test_ai_chat_with_catalog_assistant_and_sse_stream(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Cadastra conexão OpenRouter no Catálogo (/ia/provedores) e configura rota `chat`
    conn_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "OpenRouter Principal",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-openrouter-1234",
            "is_active": True,
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{conn_id}/sync-models",
        headers=auth_headers,
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["total_discovered"] >= 1
    first_model_id = sync_res.json()["models"][0]["model_id"]

    route_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/chat",
        headers=auth_headers,
        json={
            "primary_connection_id": conn_id,
            "primary_model": first_model_id,
        },
    )
    assert route_res.status_code == 200

    # 2. Cria Assistente no Agêntico (/ia/assistentes)
    asst_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Arquiteto SoftForge",
            "system_prompt": "Responda como arquiteto de software sênior.",
            "provider_connection_id": conn_id,
            "model_override": first_model_id,
            "temperature": 0.4,
            "rag_enabled": False,
        },
    )
    assert asst_res.status_code == 201
    asst_id = asst_res.json()["id"]

    # 3. Settings do Chat devem refletir o Catálogo como fonte ativa
    settings_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings",
        headers=auth_headers,
    )
    assert settings_res.status_code == 200
    settings_data = settings_res.json()
    assert settings_data["active_source"] == "catalog"
    assert settings_data["catalog_configured"] is True
    assert settings_data["active_connection_id"] == conn_id
    assert settings_data["effective_provider"] == "openrouter"

    # 4. Cria conversa vinculada ao Assistente e envia mensagem síncrona
    conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
        json={"title": "Nova Conversa", "assistant_id": asst_id},
    )
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["id"]
    assert conv_res.json()["assistant_id"] == asst_id

    sync_msg_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{conv_id}/messages",
        headers=auth_headers,
        json={
            "content": "Analise a arquitetura modular do SoftForge",
            "use_knowledge_rag": False,
            "assistant_id": asst_id,
        },
    )
    assert sync_msg_res.status_code == 200
    sync_msg_data = sync_msg_res.json()
    assert sync_msg_data["active_source"] == "catalog"
    assert sync_msg_data["assistant_message"]["provider"] == "openrouter"
    assert sync_msg_data["assistant_message"]["latency_ms"] >= 1

    # 5. Envia mensagem em streaming SSE (/messages/stream) e valida headers, frames e telemetria
    stream_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{conv_id}/messages/stream",
        headers=auth_headers,
        json={
            "content": "Agora gere um checklist SSE de produção",
            "use_knowledge_rag": False,
            "assistant_id": asst_id,
            "model_override": first_model_id,
        },
    )
    assert stream_res.status_code == 200
    assert "text/event-stream" in stream_res.headers.get("content-type", "")
    assert stream_res.headers.get("cache-control") == "no-cache"
    assert stream_res.headers.get("x-accel-buffering") == "no"

    raw_body = stream_res.text
    assert "event: meta" in raw_body
    assert "event: delta" in raw_body
    assert "event: done" in raw_body

    # 6. Verifica histórico persistido e telemetria registrada em ai_usage_logs
    detail_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{conv_id}",
        headers=auth_headers,
    )
    assert detail_res.status_code == 200
    msgs = detail_res.json()["messages"]
    assert len(msgs) == 4
    assert msgs[-1]["role"] == "assistant"
    assert msgs[-1]["provider"] == "openrouter"
    assert msgs[-1]["latency_ms"] >= 1

    usage_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/usage",
        headers=auth_headers,
    )
    assert usage_res.status_code == 200
    assert usage_res.json()["total_calls"] >= 2


@pytest.mark.asyncio
async def test_ai_chat_dev_task_linked_conversation_and_context_curation(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    db_session,
) -> None:
    import uuid as _uuid

    from src.slices.ai_chat.service import _build_optional_dev_task_interview_context
    from src.slices.dev_tasks.models import DevTask

    ws_id = test_workspace["id"]

    # Configurar chave demo no workspace
    cfg_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings/workspace",
        headers=auth_headers,
        json={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key": "sk-demo-interview-chat-5555",
            "is_active": True,
        },
    )
    assert cfg_res.status_code == 200

    # Criar tarefa diretamente em interview no banco de testes
    task_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
        json={
            "title": "Validar entrevista contextualizada",
            "instruction": "Restringir perguntas ao escopo da fatia dev_tasks.",
            "slice_name": "dev_tasks",
            "initial_status": "new",
        },
    )
    assert task_res.status_code == 201
    task_id = task_res.json()["id"]
    task_code = task_res.json()["code"]

    iv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview",
        headers=auth_headers,
    )
    assert iv_res.status_code == 200

    patch_res = await client.patch(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}",
        headers=auth_headers,
        json={"interview_summary": "## Objetivo\n- Confirmar isolamento de contexto."},
    )
    assert patch_res.status_code == 200

    # Validar contexto curado montado no serviço
    task_row = await db_session.get(DevTask, _uuid.UUID(task_id))
    assert task_row is not None
    ctx_block, has_comp = await _build_optional_dev_task_interview_context(
        db_session, _uuid.UUID(ws_id), _uuid.UUID(task_id)
    )
    assert has_comp is True
    assert task_code in ctx_block
    assert "Confirmar isolamento de contexto" in ctx_block

    # Criar conversa vinculada à DevTask e outra geral
    linked_conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
        json={"title": "Nova Conversa", "dev_task_id": task_id},
    )
    assert linked_conv_res.status_code == 201, linked_conv_res.text
    linked_conv = linked_conv_res.json()
    assert linked_conv["dev_task_id"] == task_id
    assert task_code in linked_conv["title"]

    general_conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
        json={"title": "Conversa Geral"},
    )
    assert general_conv_res.status_code == 201

    # Listagem padrão oculta conversas de tarefas para não poluir /inicio
    general_list = (
        await client.get(f"/api/v1/workspaces/{ws_id}/ai-chat/conversations", headers=auth_headers)
    ).json()
    assert [c["id"] for c in general_list] == [general_conv_res.json()["id"]]

    # Filtro explícito por dev_task_id retorna apenas a conversa da tarefa
    task_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/ai-chat/conversations?dev_task_id={task_id}",
            headers=auth_headers,
        )
    ).json()
    assert [c["id"] for c in task_list] == [linked_conv["id"]]

    # Envio de mensagem no chat vinculado funciona normalmente
    msg_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{linked_conv['id']}/messages",
        headers=auth_headers,
        json={
            "content": "Quais arquivos devemos editar?",
            "use_knowledge_rag": False,
        },
    )
    assert msg_res.status_code == 200
    assert msg_res.json()["conversation"]["dev_task_id"] == task_id


@pytest.mark.asyncio
async def test_ai_chat_assistant_linked_connection_without_global_chat_route(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    """Sem rota global `chat`, Assistente padrão com conexão+modelo vinculados ativa o chat."""
    ws_id = test_workspace["id"]

    conn_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "OpenRouter Assistente",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-openrouter-asst-9988",
            "is_active": True,
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    sync_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{conn_id}/sync-models",
        headers=auth_headers,
    )
    assert sync_res.status_code == 200
    first_model_id = sync_res.json()["models"][0]["model_id"]

    asst_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=auth_headers,
        json={
            "name": "Assistente Direto",
            "system_prompt": "Responda objetivamente.",
            "provider_connection_id": conn_id,
            "model_override": first_model_id,
            "is_default": True,
            "is_active": True,
        },
    )
    assert asst_res.status_code == 201
    asst_id = asst_res.json()["id"]

    settings_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-chat/settings",
        headers=auth_headers,
    )
    assert settings_res.status_code == 200
    settings_data = settings_res.json()
    assert settings_data["active_source"] == "catalog"
    assert settings_data["catalog_configured"] is True
    assert settings_data["active_connection_id"] == conn_id
    assert settings_data["effective_provider"] == "openrouter"
    assert settings_data["effective_model"] == first_model_id

    convs_list_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
    )
    assert convs_list_res.status_code == 200

    conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=auth_headers,
        json={"title": "Conversa Assistente", "assistant_id": asst_id},
    )
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["id"]

    msg_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations/{conv_id}/messages",
        headers=auth_headers,
        json={
            "content": "Validando vínculo direto no Assistente.",
            "use_knowledge_rag": False,
        },
    )
    assert msg_res.status_code == 200
    msg_data = msg_res.json()
    assert msg_data["active_source"] == "catalog"
    assert msg_data["assistant_message"]["provider"] == "openrouter"
    assert msg_data["assistant_message"]["model"] == first_model_id


@pytest.mark.asyncio
async def test_ai_chat_openai_compatible_blocks_ssrf_internal_url() -> None:
    """Garante bloqueio anti-SSRF para base_url interna/metadata em provedor openai_compatible."""
    from src.core.errors import AppException
    from src.slices.ai_chat.service import call_llm_provider

    with pytest.raises(AppException) as exc_info:
        await call_llm_provider(
            provider="openai_compatible",
            model="gpt-4o-mini",
            api_key="sk-real-key-1234567890",
            messages=[{"role": "user", "content": "teste"}],
            base_url="http://127.0.0.1:8080/v1",
        )
    assert exc_info.value.status_code == 400

