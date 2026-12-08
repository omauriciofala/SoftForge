import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import inspect as sa_inspect


async def _register_and_login(
    client: AsyncClient,
    prefix: str,
    full_name: str,
) -> tuple[str, dict[str, str]]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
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
    return email, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _setup_workspace_roles(
    client: AsyncClient,
) -> tuple[str, dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    _, owner_headers = await _register_and_login(client, "tpl_owner", "Owner Tpl")
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Templates", "slug": f"ws-tpl-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    admin_email, admin_headers = await _register_and_login(client, "tpl_admin", "Admin Tpl")
    r_admin = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": admin_email, "role": "admin"},
        headers=owner_headers,
    )
    assert r_admin.status_code in (200, 201)

    member_email, member_headers = await _register_and_login(client, "tpl_member", "Member Tpl")
    r_mem = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": member_email, "role": "member"},
        headers=owner_headers,
    )
    assert r_mem.status_code in (200, 201)

    viewer_email, viewer_headers = await _register_and_login(client, "tpl_viewer", "Viewer Tpl")
    r_view = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": viewer_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert r_view.status_code in (200, 201)

    return ws_id, owner_headers, admin_headers, member_headers, viewer_headers


@pytest.mark.asyncio
async def test_message_templates_seed_crud_system_protection_and_rbac(
    client: AsyncClient,
) -> None:
    """
    Valida 7YK-MN8:
    1. Tabela conversa_message_templates existente e aderente ao ORM.
    2. Seed automático idempotente de `auto_cadastro_link` + 3 defaults na primeira listagem.
    3. CRUD completo de templates customizados + unicidade de shortcut (409).
    4. Proteção de template de sistema (DELETE 400, desativar 422, remover {{link}} 422, reset 200).
    5. RBAC (VIEWER/MEMBER lêem; 403 em mutações; ADMIN/OWNER mutam) e isolamento multi-tenant.
    """
    import src.core.database as core_db

    async with core_db.engine.connect() as conn:

        def _inspect(sync_conn: Any) -> set[str]:
            return set(sa_inspect(sync_conn).get_table_names())

        tables = await conn.run_sync(_inspect)
    assert "conversa_message_templates" in tables

    ws_id, owner_h, admin_h, member_h, viewer_h = await _setup_workspace_roles(client)

    # 1. Seed automático na primeira listagem (idempotente)
    res1 = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
        headers=viewer_h,
    )
    assert res1.status_code == 200
    items1 = res1.json()
    assert len(items1) == 4
    sys_tpl = next((i for i in items1 if i["key"] == "auto_cadastro_link"), None)
    assert sys_tpl is not None
    assert sys_tpl["is_system"] is True
    assert sys_tpl["category"] == "system"
    assert "{{link}}" in sys_tpl["body"]
    assert "link" in sys_tpl["required_variables"]

    res2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
        headers=member_h,
    )
    assert res2.status_code == 200
    assert len(res2.json()) == 4

    # 2. VIEWER e MEMBER não podem criar/editar/resetar/excluir
    for h in (viewer_h, member_h):
        c_forbidden = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
            json={"title": "Bloqueado", "shortcut": "blk", "body": "Oi"},
            headers=h,
        )
        assert c_forbidden.status_code == 403
        u_forbidden = await client.patch(
            f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
            json={"body": "Novo {{link}}"},
            headers=h,
        )
        assert u_forbidden.status_code == 403
        r_forbidden = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}/reset",
            headers=h,
        )
        assert r_forbidden.status_code == 403
        d_forbidden = await client.delete(
            f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
            headers=h,
        )
        assert d_forbidden.status_code == 403

    # 3. Proteção do template de sistema
    del_sys = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
        headers=owner_h,
    )
    assert del_sys.status_code == 400

    deact_sys = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
        json={"is_active": False},
        headers=owner_h,
    )
    assert deact_sys.status_code == 422

    missing_link = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
        json={"body": "Olá! Acesse seu cadastro sem a variável."},
        headers=owner_h,
    )
    assert missing_link.status_code == 422

    # Editar mantendo {{link}} e restaurar padrão via /reset
    upd_sys = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}",
        json={"body": "*Olá {{primeiro_nome}}!* Finalize em {{validade}}: {{link}}"},
        headers=admin_h,
    )
    assert upd_sys.status_code == 200
    assert "*Olá {{primeiro_nome}}!*" in upd_sys.json()["body"]

    rst_sys = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{sys_tpl['id']}/reset",
        headers=owner_h,
    )
    assert rst_sys.status_code == 200
    assert rst_sys.json()["body"] == sys_tpl["default_body"]

    # 4. CRUD de templates customizados + normalização/unicidade de shortcut
    created = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
        json={
            "title": "Boas-vindas VIP",
            "shortcut": "/Boas Vindas",
            "body": "Olá *{{primeiro_nome}}*, bem-vindo à {{empresa}}!",
        },
        headers=admin_h,
    )
    assert created.status_code == 201
    custom_tpl = created.json()
    assert custom_tpl["shortcut"] == "boas_vindas"
    assert custom_tpl["is_system"] is False

    dup_shortcut = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
        json={
            "title": "Outro Template",
            "shortcut": "boas_vindas",
            "body": "Texto qualquer",
        },
        headers=owner_h,
    )
    assert dup_shortcut.status_code == 409

    # Filtro por categoria e busca
    only_custom = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates?category=custom&q=VIP",
        headers=viewer_h,
    )
    assert only_custom.status_code == 200
    assert len(only_custom.json()) == 1
    assert only_custom.json()[0]["id"] == custom_tpl["id"]

    # Atualizar e excluir template customizado
    upd_custom = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{custom_tpl['id']}",
        json={"is_active": False, "body": "Mensagem atualizada"},
        headers=owner_h,
    )
    assert upd_custom.status_code == 200
    assert upd_custom.json()["is_active"] is False

    # Isolamento multi-tenant
    _, other_owner_h = await _register_and_login(client, "tpl_other", "Other Owner")
    ws_other_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Outro WS", "slug": f"ws-other-{uuid.uuid4().hex[:6]}"},
        headers=other_owner_h,
    )
    assert ws_other_resp.status_code == 201
    ws_other_id = ws_other_resp.json()["id"]

    cross_upd = await client.patch(
        f"/api/v1/workspaces/{ws_other_id}/conversa/message-templates/{custom_tpl['id']}",
        json={"title": "Invasão"},
        headers=other_owner_h,
    )
    assert cross_upd.status_code == 404

    del_custom = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates/{custom_tpl['id']}",
        headers=admin_h,
    )
    assert del_custom.status_code == 204


@pytest.mark.asyncio
async def test_message_templates_migrates_legacy_quick_replies(client: AsyncClient) -> None:
    """Valida migração suave de quick_replies legados salvos em WorkspaceSliceConfig na primeira listagem."""
    _, owner_h = await _register_and_login(client, "tpl_mig", "Owner Mig")
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Migracao", "slug": f"ws-mig-{uuid.uuid4().hex[:6]}"},
        headers=owner_h,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    # Salva quick_replies legados via endpoint de settings do slice conversa_inbox
    put_cfg = await client.put(
        f"/api/v1/workspaces/{ws_id}/slices/conversa_inbox/settings",
        json={
            "is_enabled": True,
            "audit_mutations": True,
            "emit_webhooks": True,
            "custom_params": {
                "quick_replies": [
                    "Atalho legado 1: já estamos verificando.",
                    "Atalho legado 2: obrigado pelo contato!",
                ]
            },
            "role_permissions": {},
        },
        headers=owner_h,
    )
    assert put_cfg.status_code == 200

    res = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/message-templates",
        headers=owner_h,
    )
    assert res.status_code == 200
    items = res.json()
    bodies = [i["body"] for i in items]
    assert "Atalho legado 1: já estamos verificando." in bodies
    assert "Atalho legado 2: obrigado pelo contato!" in bodies
    assert any(i["key"] == "auto_cadastro_link" and i["is_system"] for i in items)
