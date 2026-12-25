"""Testes assíncronos de Solicitações (SOL-XXXX) e Via Expressa vs. Via Completa (ADR-0025)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


async def _bootstrap_workspace_and_project(client: AsyncClient, email: str = "sol-owner@example.com"):
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Operador Teste"},
    )
    assert reg.status_code in (200, 201), reg.text
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "SoftForge Solicitations Test", "slug": f"ws-{email.split('@')[0]}"},
        headers=headers,
    )
    assert ws_res.status_code == 201, ws_res.text
    ws_id = ws_res.json()["id"]

    proj_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={
            "name": "RDO Obras",
            "slug": "rdo-obras",
            "domain": "rdo.redepronta.com",
            "dev_path": "/var/www/dev2-rdo.redepronta.com",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    proj_id = proj_res.json()["id"]
    return ws_id, proj_id, headers


@pytest.mark.asyncio
async def test_solicitation_lifecycle_thread_and_auto_close_on_task_approval(client: AsyncClient) -> None:
    ws_id, proj_id, headers = await _bootstrap_workspace_and_project(client, "sol-flow@example.com")

    # 1. Etiquetas padrão são semeadas automaticamente
    lbl_res = await client.get(f"/api/v1/workspaces/{ws_id}/solicitations/labels", headers=headers)
    assert lbl_res.status_code == 200, lbl_res.text
    slugs = {item["slug"] for item in lbl_res.json()}
    assert {"bug", "melhoria", "ideia", "duvida", "urgente"}.issubset(slugs)

    # 2. Cria Solicitação vinculada a Projeto + etiquetas
    create_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/solicitations",
        json={
            "title": "Miniaturas cortadas no RDO",
            "body": "As fotos estão cortando as bordas na galeria.",
            "project_id": proj_id,
            "label_slugs": ["bug", "urgente"],
        },
        headers=headers,
    )
    assert create_res.status_code == 201, create_res.text
    sol = create_res.json()
    assert sol["code"] == "SOL-0001"
    assert sol["status"] == "aberta"
    assert sol["project_id"] == proj_id
    assert {lbl["slug"] for lbl in sol["labels"]} == {"bug", "urgente"}

    # 3. Comentário humano promove para em_discussao; comentário de agente também funciona
    msg1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001/messages",
        json={"content": "Acontece principalmente em fotos verticais."},
        headers=headers,
    )
    assert msg1.status_code == 201, msg1.text
    assert msg1.json()["author_type"] == "human"

    msg2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001/messages",
        json={
            "content": "Identifiquei o object-cover na galeria. Escopo pequeno, ideal para Via Expressa.",
            "author_type": "agent",
            "author_name": "antigravity",
        },
        headers=headers,
    )
    assert msg2.status_code == 201, msg2.text
    assert msg2.json()["author_type"] == "agent"

    detail = (await client.get(f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001", headers=headers)).json()
    assert detail["status"] == "em_discussao"
    assert len(detail["messages"]) == 2

    # 4. Converte Solicitação em Tarefa Expressa
    conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001/convert-to-task",
        json={
            "execution_mode": "express",
            "slice_name": "rdo",
            "task_type": "bugfix",
            "priority": "high",
        },
        headers=headers,
    )
    assert conv_res.status_code == 201, conv_res.text
    task = conv_res.json()
    assert task["execution_mode"] == "express"
    assert task["project_id"] == proj_id
    assert "SOL-0001" in task["solicitation_codes"]

    # Solicitação virou convertida
    detail_after_conv = (
        await client.get(f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001", headers=headers)
    ).json()
    assert detail_after_conv["status"] == "convertida"
    assert detail_after_conv["linked_tasks_count"] == 1

    # 5. Via Expressa permite claim direto de 'new' (pulando entrevista e plano)
    claim_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task['code']}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_res.status_code == 200, claim_res.text
    assert claim_res.json()["status"] == "in_progress"

    # 6. Submit -> Homologação -> Approve -> Fecha Solicitação automaticamente
    sub_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task['code']}/submit",
        json={
            "summary": "Trocado object-cover por object-contain na galeria.",
            "dev_commit_sha": "abc1234",
            "execute_verification": False,
        },
        headers=headers,
    )
    assert sub_res.status_code == 200, sub_res.text
    assert sub_res.json()["status"] == "review"

    app_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task['code']}/approve",
        json={"prod_version": "v1.9.9", "author": "Operador"},
        headers=headers,
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["status"] == "completed"

    final_sol = (
        await client.get(f"/api/v1/workspaces/{ws_id}/solicitations/SOL-0001", headers=headers)
    ).json()
    assert final_sol["status"] == "fechada"
    assert final_sol["closed_at"] is not None
    assert any(m["event_type"] == "auto_closed" for m in final_sol["messages"])


@pytest.mark.asyncio
async def test_express_task_can_escalate_to_full_and_full_blocks_direct_claim(client: AsyncClient) -> None:
    ws_id, proj_id, headers = await _bootstrap_workspace_and_project(client, "sol-escalate@example.com")

    # Tarefa Completa (default) continua bloqueando claim direto de 'new'
    full_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Refatoração ampla de banco",
            "project_id": proj_id,
            "initial_status": "new",
        },
        headers=headers,
    )
    assert full_res.status_code == 201, full_res.text
    full_code = full_res.json()["code"]
    assert full_res.json()["execution_mode"] == "full"

    blocked_claim = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{full_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert blocked_claim.status_code == 400

    # Tarefa Expressa assume direto e pode escalar para Via Completa (2. Entrevista)
    exp_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Ajuste rápido que virou migração",
            "project_id": proj_id,
            "execution_mode": "express",
            "initial_status": "new",
        },
        headers=headers,
    )
    assert exp_res.status_code == 201, exp_res.text
    exp_code = exp_res.json()["code"]

    claim_exp = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{exp_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_exp.status_code == 200, claim_exp.text

    esc_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{exp_code}/escalate",
        json={"reason": "Exige nova coluna no banco e decisão de contrato."},
        headers=headers,
    )
    assert esc_res.status_code == 200, esc_res.text
    assert esc_res.json()["execution_mode"] == "full"
    assert esc_res.json()["status"] == "interview"
