"""Testes automatizados da fatia `design_studio`: Blueprints BP-XXXX, Blocos Compostos, Materialização e MCP."""

from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import create_access_token
from src.core.security import get_password_hash as hash_password
from src.slices.auth.models import User
from src.slices.design_studio import dev_bridge_router as router_mod
from src.slices.mcp.service import execute_mcp_tool
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


@pytest.mark.asyncio
async def test_design_studio_blueprints_and_blocks_crud_with_tenant_isolation(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    db_session: AsyncSession,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Criar dois blueprints e verificar código sequencial BP-0001 e BP-0002
    res_bp1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints",
        headers=auth_headers,
        json={
            "name": "Painel de Frotas",
            "design_system": "sf-design",
            "target_feature": "frotas",
            "layout_json": [
                {"id": "n1", "component": "KpiCard", "colSpan": 4, "props": {"label": "Veículos", "value": "42"}}
            ],
            "generated_tsx": "export const PainelDeFrotasView = () => null;",
        },
    )
    assert res_bp1.status_code == 201, res_bp1.text
    bp1 = res_bp1.json()
    assert bp1["code"] == "BP-0001"
    assert bp1["sequence_number"] == 1

    res_bp2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints",
        headers=auth_headers,
        json={
            "name": "Ordens de Serviço",
            "layout_json": [],
            "generated_tsx": "export const OrdensView = () => null;",
        },
    )
    assert res_bp2.status_code == 201
    assert res_bp2.json()["code"] == "BP-0002"

    # 2. Buscar por código BP-0001 e atualizar
    res_get = await client.get(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints/bp-0001",
        headers=auth_headers,
    )
    assert res_get.status_code == 200
    assert res_get.json()["name"] == "Painel de Frotas"

    res_upd = await client.put(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints/BP-0001",
        headers=auth_headers,
        json={"name": "Painel de Frotas V2"},
    )
    assert res_upd.status_code == 200
    assert res_upd.json()["name"] == "Painel de Frotas V2"

    # 3. Criar bloco composto e verificar upsert por slug
    res_blk = await client.post(
        f"/api/v1/workspaces/{ws_id}/design-studio/blocks",
        headers=auth_headers,
        json={
            "name": "Faixa KPI Padrão",
            "category": "dados",
            "nodes_json": [{"component": "KpiCard", "colSpan": 3, "props": {"label": "Total"}}],
        },
    )
    assert res_blk.status_code == 201
    blk = res_blk.json()
    assert blk["slug"] == "faixa-kpi-padr-o" or blk["slug"].startswith("faixa-kpi")

    res_list_blk = await client.get(
        f"/api/v1/workspaces/{ws_id}/design-studio/blocks",
        headers=auth_headers,
    )
    assert res_list_blk.status_code == 200
    assert len(res_list_blk.json()) == 1

    # 4. Isolamento multi-tenant: outro usuário em outro workspace não acessa BP-0001
    other_user = User(
        id=uuid.uuid4(),
        email=f"other-design-{uuid.uuid4().hex[:8]}@example.com",
        full_name="Outro Admin",
        hashed_password=hash_password("TestPass123!"),
        is_active=True,
        is_superuser=False,
    )
    other_ws = Workspace(
        id=uuid.uuid4(),
        name="Outro Workspace",
        slug=f"outro-ws-{uuid.uuid4().hex[:6]}",
        owner_id=other_user.id,
    )
    db_session.add_all([other_user, other_ws])
    await db_session.flush()
    db_session.add(
        WorkspaceMember(
            workspace_id=other_ws.id,
            user_id=other_user.id,
            role=WorkspaceRole.OWNER,
        )
    )
    await db_session.commit()

    other_token = create_access_token({"sub": str(other_user.id)})
    other_headers = {"Authorization": f"Bearer {other_token}"}

    res_forbidden = await client.get(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints",
        headers=other_headers,
    )
    assert res_forbidden.status_code == 403

    res_other_empty = await client.get(
        f"/api/v1/workspaces/{other_ws.id}/design-studio/blueprints",
        headers=other_headers,
    )
    assert res_other_empty.status_code == 200
    assert res_other_empty.json() == []


@pytest.mark.asyncio
async def test_design_studio_mcp_tools_return_blueprints_and_blocks(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    db_session: AsyncSession,
) -> None:
    ws_id = uuid.UUID(test_workspace["id"])

    await client.post(
        f"/api/v1/workspaces/{ws_id}/design-studio/blueprints",
        headers=auth_headers,
        json={
            "name": "Tela Clientes",
            "target_feature": "clientes",
            "layout_json": [{"id": "c1", "component": "DataTableCard", "colSpan": 12, "props": {}}],
            "generated_tsx": "export const TelaClientesView = () => <div />;",
        },
    )
    await client.post(
        f"/api/v1/workspaces/{ws_id}/design-studio/blocks",
        headers=auth_headers,
        json={
            "slug": "filtro-padrao",
            "name": "Filtro Padrão",
            "category": "formularios",
            "nodes_json": [{"component": "ClearableInput", "colSpan": 6, "props": {}}],
        },
    )

    owner = (await db_session.get(User, uuid.UUID(test_workspace["owner_id"])))
    assert owner is not None

    list_res = await execute_mcp_tool(
        session=db_session,
        workspace_id=ws_id,
        user=owner,
        tool_name="list_design_blueprints",
        arguments={},
    )
    assert list_res.is_error is False
    list_data = json.loads(list_res.content[0]["text"])
    assert list_data["total"] >= 1
    code = list_data["blueprints"][0]["code"]

    get_res = await execute_mcp_tool(
        session=db_session,
        workspace_id=ws_id,
        user=owner,
        tool_name="get_design_blueprint",
        arguments={"blueprint_ref": code},
    )
    assert get_res.is_error is False
    bp_data = json.loads(get_res.content[0]["text"])
    assert bp_data["code"] == code
    assert "TelaClientesView" in bp_data["generated_tsx"]

    blk_res = await execute_mcp_tool(
        session=db_session,
        workspace_id=ws_id,
        user=owner,
        tool_name="list_design_blocks",
        arguments={},
    )
    assert blk_res.is_error is False
    blk_data = json.loads(blk_res.content[0]["text"])
    assert any(b["slug"] == "filtro-padrao" for b in blk_data["blocks"])


@pytest.mark.asyncio
async def test_materialize_blueprint_blocked_in_production_and_works_in_dev(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert test_workspace["id"]

    payload = {
        "blueprint_code": "BP-0001",
        "feature_slug": "demo_bp",
        "component_name": "DemoBpView",
        "tsx_content": "import React from 'react';\nexport const DemoBpView = () => <div />;\n",
    }

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    res_prod = await client.post(
        "/api/v1/design-mode/materialize-blueprint",
        headers=auth_headers,
        json=payload,
    )
    assert res_prod.status_code == 404

    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")

    async def fake_bridge(req: dict, timeout: float = 15.0) -> dict:
        assert req["action"] == "materialize_blueprint"
        return {
            "ok": True,
            "file": "apps/web/src/features/demo_bp/DemoBpView.tsx",
            "commit_sha": "abc1234",
            "commit_subject": "ui(design): materializar blueprint BP-0001",
        }

    monkeypatch.setattr(router_mod, "call_design_bridge", fake_bridge)
    res_dev = await client.post(
        "/api/v1/design-mode/materialize-blueprint",
        headers=auth_headers,
        json=payload,
    )
    assert res_dev.status_code == 200
    assert res_dev.json()["file"] == "apps/web/src/features/demo_bp/DemoBpView.tsx"
