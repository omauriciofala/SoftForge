import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import false, update

import src.core.database as core_db
from src.slices.auth.models import User
from src.slices.workspaces.service import ensure_workspace_system_roles, get_workspace


@pytest.mark.asyncio
async def test_workspace_and_rbac_flow(client: AsyncClient) -> None:
    """Valida ciclo completo de criação de workspace, RBAC, alteração de cargos e exclusão de membro."""
    # 1. Cria usuário Owner
    owner_email = f"owner_{uuid.uuid4().hex[:6]}@company.com"
    owner_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": owner_email,
            "password": "Password123!",
            "full_name": "Workspace Owner",
        },
    )
    assert owner_reg.status_code == 201
    owner_token_res = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_headers = {"Authorization": f"Bearer {owner_token_res.json()['access_token']}"}

    # 2. Cria usuário Convidado
    guest_email = f"guest_{uuid.uuid4().hex[:6]}@company.com"
    guest_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": guest_email,
            "password": "Password123!",
            "full_name": "Guest Member",
        },
    )
    assert guest_reg.status_code == 201
    guest_data = guest_reg.json()
    guest_user_id = guest_data["id"]

    guest_token_res = await client.post(
        "/api/v1/auth/login",
        json={"email": guest_email, "password": "Password123!"},
    )
    guest_headers = {"Authorization": f"Bearer {guest_token_res.json()['access_token']}"}

    # 3. Owner cria um workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Acme Corporation"},
        headers=owner_headers,
    )
    assert ws_res.status_code == 201, ws_res.text
    ws_data = ws_res.json()
    assert ws_data["name"] == "Acme Corporation"
    assert ws_data["role"] == "owner"
    workspace_id = ws_data["id"]

    # 4. Guest tenta acessar o workspace antes de ser adicionado (deve receber 403 Forbidden)
    forbidden_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}",
        headers=guest_headers,
    )
    assert forbidden_res.status_code == 403

    # 5. Owner adiciona Guest como MEMBER
    add_member_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": guest_email, "role": "member"},
        headers=owner_headers,
    )
    assert add_member_res.status_code == 201, add_member_res.text
    assert add_member_res.json()["role"] == "member"

    # 6. Guest agora consegue acessar e visualizar membros
    guest_view_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=guest_headers,
    )
    assert guest_view_res.status_code == 200
    members = guest_view_res.json()
    assert len(members) == 2

    # 7. Owner promove Guest para ADMIN
    patch_role_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{guest_user_id}",
        json={"role": "admin"},
        headers=owner_headers,
    )
    assert patch_role_res.status_code == 200
    assert patch_role_res.json()["role"] == "admin"

    # 8. Proteção do Owner: tentativa de remover o Owner deve retornar 400
    owner_user_id = ws_data["owner_id"]
    cannot_remove_owner = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{owner_user_id}",
        headers=owner_headers,
    )
    assert cannot_remove_owner.status_code == 400

    # 9. Remoção do Guest do workspace
    remove_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{guest_user_id}",
        headers=owner_headers,
    )
    assert remove_res.status_code == 204

    # 10. Guest tenta acessar novamente e recebe 403
    forbidden_again = await client.get(
        f"/api/v1/workspaces/{workspace_id}",
        headers=guest_headers,
    )
    assert forbidden_again.status_code == 403


@pytest.mark.asyncio
async def test_workspace_invites_flow_and_acceptance(client: AsyncClient) -> None:
    """Valida fluxo de envio de convite, renovação, aceitação e revogação."""
    # 1. Cria usuário Admin/Owner
    admin_email = f"ws_admin_{uuid.uuid4().hex[:6]}@enterprise.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": admin_email, "password": "Password123!", "full_name": "Team Admin"},
    )
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "Password123!"},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    # 2. Cria Workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Enterprise Workspace"},
        headers=admin_headers,
    )
    workspace_id = ws_res.json()["id"]

    # 3. Envia convite de equipe para novo colaborador
    invite_email = f"developer_{uuid.uuid4().hex[:6]}@external.com"
    invite_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/invites",
        json={"email": invite_email, "role": "member"},
        headers=admin_headers,
    )
    assert invite_res.status_code == 201
    invite_data = invite_res.json()
    assert invite_data["email"] == invite_email
    assert invite_data["role"] == "member"
    assert invite_data["status"] == "pending"
    assert "token" in invite_data
    token = invite_data["token"]
    assert invite_data["id"] is not None

    # 4. Listar convites ativos
    list_invites_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/invites",
        headers=admin_headers,
    )
    assert list_invites_res.status_code == 200
    assert list_invites_res.json()["total"] >= 1

    # 5. Criar conta do desenvolvedor convidado
    await client.post(
        "/api/v1/auth/register",
        json={"email": invite_email, "password": "Password123!", "full_name": "Dev Collaborator"},
    )
    dev_login = await client.post(
        "/api/v1/auth/login",
        json={"email": invite_email, "password": "Password123!"},
    )
    dev_headers = {"Authorization": f"Bearer {dev_login.json()['access_token']}"}

    # 6. Desenvolvedor aceita o convite via token
    accept_res = await client.post(
        "/api/v1/workspaces/invites/accept",
        json={"token": token},
        headers=dev_headers,
    )
    assert accept_res.status_code == 200
    accepted_ws = accept_res.json()
    assert accepted_ws["id"] == workspace_id
    assert accepted_ws["role"] == "member"

    # 7. Desenvolvedor agora consegue visualizar o workspace
    ws_view = await client.get(
        f"/api/v1/workspaces/{workspace_id}",
        headers=dev_headers,
    )
    assert ws_view.status_code == 200

    # 8. Não é permitido convidar alguém que já é membro ativo
    duplicate_invite_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/invites",
        json={"email": invite_email, "role": "viewer"},
        headers=admin_headers,
    )
    assert duplicate_invite_res.status_code == 400
    assert "já é membro ativo" in duplicate_invite_res.json()["message"]

    # 9. Teste de revogação de convite
    other_email = f"other_{uuid.uuid4().hex[:6]}@external.com"
    other_invite_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/invites",
        json={"email": other_email, "role": "viewer"},
        headers=admin_headers,
    )
    other_invite_id = other_invite_res.json()["id"]
    other_token = other_invite_res.json()["token"]

    revoke_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/invites/{other_invite_id}",
        headers=admin_headers,
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["status"] == "revoked"

    # Tentativa de aceitar convite revogado deve falhar
    failed_accept = await client.post(
        "/api/v1/workspaces/invites/accept",
        json={"token": other_token},
        headers=dev_headers,
    )
    assert failed_accept.status_code == 404


@pytest.mark.asyncio
async def test_workspace_custom_roles_permissions_and_slice_settings_drawer(
    client: AsyncClient,
) -> None:
    """Valida criação de papéis customizados, matriz de permissões e Drawer Central por Slice (Owner)."""
    owner_email = f"owner_rbac_{uuid.uuid4().hex[:6]}@company.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "RBAC Owner"},
    )
    owner_login = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

    admin_email = f"admin_rbac_{uuid.uuid4().hex[:6]}@company.com"
    admin_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": admin_email, "password": "Password123!", "full_name": "RBAC Admin"},
    )
    admin_user_id = admin_reg.json()["id"]
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "Password123!"},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "RBAC Matrix Corp"},
        headers=owner_headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # Adiciona segundo usuário como ADMIN
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": admin_email, "role": "admin"},
        headers=owner_headers,
    )

    # 1. Listar papéis deve retornar os 4 papéis nativos inicializados
    roles_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/roles",
        headers=owner_headers,
    )
    assert roles_res.status_code == 200
    roles = roles_res.json()
    role_keys = [r["role_key"] for r in roles]
    assert "owner" in role_keys
    assert "admin" in role_keys
    assert "member" in role_keys
    assert "viewer" in role_keys

    # 2. Criar papel customizado "Gestor Financeiro"
    create_role_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/roles",
        json={
            "name": "Gestor Financeiro",
            "role_key": "financeiro",
            "description": "Responsável por Billing & Pix e Auditoria financeira.",
            "base_role": "member",
            "permissions": {
                "billing": {
                    "view": True,
                    "create": True,
                    "edit": True,
                    "delete": False,
                    "manage": True,
                }
            },
        },
        headers=owner_headers,
    )
    assert create_role_res.status_code == 201, create_role_res.text
    custom_role = create_role_res.json()
    assert custom_role["role_key"] == "financeiro"
    assert custom_role["is_system"] is False
    assert custom_role["permissions"]["billing"]["manage"] is True

    # 3. Atribuir o papel customizado ao membro
    assign_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{admin_user_id}",
        json={"role": "member", "custom_role_key": "financeiro"},
        headers=owner_headers,
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["custom_role_key"] == "financeiro"

    # 4. Consultar configurações do Slice 'projects' (Drawer Central) e listagem Multi-App
    slices_list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/slices",
        headers=owner_headers,
    )
    assert slices_list_res.status_code == 200
    slices_list = slices_list_res.json()
    projects_cfg = next(s for s in slices_list if s["slice_id"] == "projects")
    whatsapp_cfg = next(s for s in slices_list if s["slice_id"] == "whatsapp")
    members_cfg = next(s for s in slices_list if s["slice_id"] == "members")
    legendarios_cfg = next(s for s in slices_list if s["slice_id"] == "legendarios")
    assert projects_cfg["app_id"] == "agentico"
    assert projects_cfg["app_label"] == "Agêntico"
    assert whatsapp_cfg["app_id"] == "conversa"
    assert whatsapp_cfg["app_label"] == "Conversa"
    assert members_cfg["app_id"] == "pessoas"
    assert members_cfg["app_label"] == "Pessoas"
    assert legendarios_cfg["app_id"] == "legendarios"
    assert legendarios_cfg["app_label"] == "Legendários"
    assert legendarios_cfg["is_enabled"] is False

    legendarios_get_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/slices/legendarios/settings",
        headers=owner_headers,
    )
    assert legendarios_get_res.status_code == 200
    assert legendarios_get_res.json()["is_enabled"] is False

    legendarios_enable_res = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/legendarios/settings",
        json={"is_enabled": True},
        headers=owner_headers,
    )
    assert legendarios_enable_res.status_code == 200
    assert legendarios_enable_res.json()["is_enabled"] is True

    slices_after_enable = await client.get(
        f"/api/v1/workspaces/{workspace_id}/slices",
        headers=owner_headers,
    )
    assert slices_after_enable.status_code == 200
    assert (
        next(s for s in slices_after_enable.json() if s["slice_id"] == "legendarios")["is_enabled"]
        is True
    )

    slice_get_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/slices/projects/settings",
        headers=owner_headers,
    )
    assert slice_get_res.status_code == 200
    slice_settings = slice_get_res.json()
    assert slice_settings["slice_id"] == "projects"
    assert slice_settings["app_id"] == "agentico"
    assert slice_settings["is_enabled"] is True

    # 5. Não-Owner não pode alterar configurações do Drawer do Slice (403 Forbidden)
    forbidden_slice_put = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/projects/settings",
        json={"is_enabled": False},
        headers=admin_headers,
    )
    assert forbidden_slice_put.status_code == 403

    # 6. Owner atualiza configurações e permissões do Slice 'projects' pelo Drawer
    owner_slice_put = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/projects/settings",
        json={
            "is_enabled": True,
            "audit_mutations": True,
            "emit_webhooks": False,
            "custom_params": {"default_task_priority": "high", "require_description": True},
            "role_permissions": {
                "financeiro": {
                    "view": True,
                    "create": False,
                    "edit": False,
                    "delete": False,
                    "manage": False,
                },
                "member": {
                    "view": True,
                    "create": True,
                    "edit": True,
                    "delete": True,
                    "manage": False,
                },
            },
        },
        headers=owner_headers,
    )
    assert owner_slice_put.status_code == 200
    updated_slice = owner_slice_put.json()
    assert updated_slice["emit_webhooks"] is False
    assert updated_slice["custom_params"]["default_task_priority"] == "high"
    fin_entry = next(
        r for r in updated_slice["role_permissions"] if r["role_key"] == "financeiro"
    )
    assert fin_entry["permissions"]["create"] is False

    # 7. Proteção de papéis nativos: não pode excluir 'owner' ou 'admin'
    del_sys_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/roles/admin",
        headers=owner_headers,
    )
    assert del_sys_res.status_code == 400

    # 8. Excluir papel customizado 'financeiro'
    del_custom_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/roles/financeiro",
        headers=owner_headers,
    )
    assert del_custom_res.status_code == 204


@pytest.mark.asyncio
async def test_provision_user_from_pessoas_lifecycle_and_password_reset(
    client: AsyncClient,
) -> None:
    """Valida criação de usuário a partir de Pessoas (senha imediata e convite), reset de senha e suspensão."""
    owner_email = f"owner_pes_{uuid.uuid4().hex[:6]}@company.com"
    owner_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "Owner Pessoas"},
    )
    assert owner_reg.status_code == 201
    owner_user_id = owner_reg.json()["id"]
    owner_login = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Rede Pronta Pessoas Test"},
        headers=owner_headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 1. Cadastra Colaborador em Pessoas (sem e-mail inicialmente, como na base real)
    person_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=owner_headers,
        json={
            "name": "Lucas Andrade",
            "person_type": "PF",
            "is_employee": True,
        },
    )
    assert person_res.status_code == 200
    person = person_res.json()
    person_id = person["id"]
    assert person["is_user"] is False

    # 2. Cria Usuário com Acesso Imediato (senha inicial) a partir dessa Pessoa
    colab_email = f"lucas_{uuid.uuid4().hex[:6]}@exemplo.com"
    provision_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": colab_email,
            "role": "admin",
            "person_id": person_id,
            "initial_password": "InitialPass123!",
        },
    )
    assert provision_res.status_code == 201, provision_res.text
    provisioned = provision_res.json()
    assert provisioned["user_created"] is True
    assert provisioned["person_id"] == person_id
    assert provisioned["person_code"] == person["code"]
    assert provisioned["full_name"] == "LUCAS ANDRADE"
    colab_user_id = provisioned["user_id"]

    # 3. Novo usuário faz login imediatamente com a senha inicial
    colab_login = await client.post(
        "/api/v1/auth/login",
        json={"email": colab_email, "password": "InitialPass123!"},
    )
    assert colab_login.status_code == 200
    colab_headers = {"Authorization": f"Bearer {colab_login.json()['access_token']}"}

    # 4. Admin não pode redefinir a senha do Owner (403 Forbidden)
    forbidden_reset = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members/{owner_user_id}/reset-password",
        headers=colab_headers,
        json={"new_password": "HackedOwnerPassword9!"},
    )
    assert forbidden_reset.status_code == 403

    # 5. Owner redefine a senha do colaborador e valida novo login
    ok_reset = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members/{colab_user_id}/reset-password",
        headers=owner_headers,
        json={"new_password": "ResetPass456!"},
    )
    assert ok_reset.status_code == 200

    relogin = await client.post(
        "/api/v1/auth/login",
        json={"email": colab_email, "password": "ResetPass456!"},
    )
    assert relogin.status_code == 200
    colab_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

    # 6. Bloquear a Pessoa em Pessoas suspende imediatamente o acesso ao Workspace (403)
    block_res = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=owner_headers,
        json={"status": "blocked"},
    )
    assert block_res.status_code == 200
    assert block_res.json()["access_suspended"] is True

    suspended_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=colab_headers,
    )
    assert suspended_check.status_code == 403

    # 7. Reativar acesso via PATCH /members/{user_id} restaura acesso imediatamente
    reactivate_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{colab_user_id}",
        headers=owner_headers,
        json={"reactivate_person_access": True},
    )
    assert reactivate_res.status_code == 200
    assert reactivate_res.json()["access_suspended"] is False

    active_again = await client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=colab_headers,
    )
    assert active_again.status_code == 200

    # 8. Revogar acesso em Usuários preserva a Pessoa intacta em Pessoas com is_user=False
    revoke_member_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{colab_user_id}",
        headers=owner_headers,
    )
    assert revoke_member_res.status_code == 204

    persons_list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list",
        headers=owner_headers,
    )
    assert persons_list_res.status_code == 200
    preserved_person = next(p for p in persons_list_res.json() if p["id"] == person_id)
    assert preserved_person["name"] == "LUCAS ANDRADE"
    assert preserved_person["is_user"] is False
    assert preserved_person["user_id"] is None
    assert preserved_person["ct_main_email"] == colab_email


@pytest.mark.asyncio
async def test_workspace_member_allowed_modules_enforcement(client: AsyncClient) -> None:
    """Valida allowed_modules em WorkspaceMember, bloqueio 403 MODULE_ACCESS_RESTRICTED e POST /workspaces."""
    owner_email = f"mod_owner_{uuid.uuid4().hex[:6]}@company.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "Mod Owner"},
    )
    owner_login = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Revenda Restrita"},
        headers=owner_headers,
    )
    assert ws_res.status_code == 201
    ws_data = ws_res.json()
    workspace_id = ws_data["id"]
    assert ws_data["allowed_modules"] is None

    # Owner não pode ter módulos restringidos
    restrict_owner = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{ws_data['owner_id']}",
        headers=owner_headers,
        json={"allowed_modules": ["carroz"]},
    )
    assert restrict_owner.status_code == 400

    # Adiciona usuário restrito ao módulo Carroz (com maiúsculas/espaços para validar normalização)
    carroz_email = f"carroz_only_{uuid.uuid4().hex[:6]}@company.com"
    add_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": carroz_email,
            "role": "admin",
            "person_name": "Vendedor Carroz",
            "initial_password": "Password123!",
            "allowed_modules": [" Carroz ", "carroz"],
        },
    )
    assert add_res.status_code == 201, add_res.text
    added = add_res.json()
    assert added["allowed_modules"] == ["carroz"]
    carroz_user_id = added["user_id"]

    carroz_login = await client.post(
        "/api/v1/auth/login",
        json={"email": carroz_email, "password": "Password123!"},
    )
    assert carroz_login.status_code == 200
    carroz_headers = {"Authorization": f"Bearer {carroz_login.json()['access_token']}"}

    # GET /workspaces e GET /workspaces/{id} expõem allowed_modules=['carroz']
    ws_list = await client.get("/api/v1/workspaces", headers=carroz_headers)
    assert ws_list.status_code == 200
    assert ws_list.json()[0]["allowed_modules"] == ["carroz"]

    ws_detail = await client.get(f"/api/v1/workspaces/{workspace_id}", headers=carroz_headers)
    assert ws_detail.status_code == 200
    assert ws_detail.json()["allowed_modules"] == ["carroz"]

    # Acesso ao módulo permitido (/carroz/*) funciona
    carroz_store = await client.get(
        f"/api/v1/workspaces/{workspace_id}/carroz/store",
        headers=carroz_headers,
    )
    assert carroz_store.status_code == 200

    # Acesso a módulos não permitidos retorna 403 MODULE_ACCESS_RESTRICTED
    for blocked_path in (
        f"/api/v1/workspaces/{workspace_id}/members",
        f"/api/v1/workspaces/{workspace_id}/pessoas/list",
        f"/api/v1/workspaces/{workspace_id}/roles",
    ):
        blocked = await client.get(blocked_path, headers=carroz_headers)
        assert blocked.status_code == 403, blocked.text
        assert blocked.json()["error"] == "MODULE_ACCESS_RESTRICTED"

    # Usuário exclusivamente restrito não pode criar novos workspaces
    create_ws_blocked = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Bypass"},
        headers=carroz_headers,
    )
    assert create_ws_blocked.status_code == 403
    assert create_ws_blocked.json()["error"] == "MODULE_ACCESS_RESTRICTED"

    # Alterar apenas o cargo preserva allowed_modules=['carroz']
    patch_role_only = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{carroz_user_id}",
        headers=owner_headers,
        json={"role": "member"},
    )
    assert patch_role_only.status_code == 200
    assert patch_role_only.json()["role"] == "member"
    assert patch_role_only.json()["allowed_modules"] == ["carroz"]

    # Enviar allowed_modules=None restaura acesso completo ao SoftForge
    restore_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{carroz_user_id}",
        headers=owner_headers,
        json={"allowed_modules": None},
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["allowed_modules"] is None

    members_ok = await client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=carroz_headers,
    )
    assert members_ok.status_code == 200





async def _owner_with_workspace(client: AsyncClient) -> tuple[dict[str, str], str, str]:
    email = f"owner_{uuid.uuid4().hex[:6]}@company.com"
    credentials = {"email": email, "password": "Password123!"}
    registered = await client.post("/api/v1/auth/register", json={**credentials, "full_name": "Dona da Área"})
    login = await client.post("/api/v1/auth/login", json=credentials)
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = await client.post("/api/v1/workspaces", json={"name": "Área de Teste"}, headers=headers)
    return headers, created.json()["id"], registered.json()["id"]


@pytest.mark.asyncio
async def test_members_list_survives_legacy_invalid_email(client: AsyncClient) -> None:
    """Um cadastro legado com e-mail fora do padrão não pode derrubar a lista inteira."""
    headers, workspace_id, user_id = await _owner_with_workspace(client)
    async with core_db.AsyncSessionLocal() as session:
        await session.execute(
            update(User).where(User.id == uuid.UUID(user_id)).values(email="admin@sandbox.local")
        )
        await session.commit()

    res = await client.get(f"/api/v1/workspaces/{workspace_id}/members", headers=headers)

    assert res.status_code == 200, res.text
    assert [m["email"] for m in res.json()] == ["admin@sandbox.local"]


@pytest.mark.asyncio
async def test_system_roles_creation_tolerates_concurrent_request(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Quem perde a corrida de criação dos papéis nativos usa os que a outra requisição criou."""
    _, workspace_id, _ = await _owner_with_workspace(client)
    ws_id = uuid.UUID(workspace_id)
    async with core_db.AsyncSessionLocal() as winner:
        await ensure_workspace_system_roles(winner, ws_id)

    async with core_db.AsyncSessionLocal() as loser:
        workspace = await get_workspace(loser, ws_id)
        real_execute = loser.execute
        calls = 0

        async def stale_first_read(statement: Any, *args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            # A primeira leitura acontece antes de a outra requisição gravar.
            return await real_execute(statement.where(false()) if calls == 1 else statement, *args, **kwargs)

        monkeypatch.setattr(loser, "execute", stale_first_read)
        roles = await ensure_workspace_system_roles(loser, ws_id)

        assert sorted(r.role_key for r in roles) == ["admin", "member", "owner", "viewer"]
        # A sessão continua utilizável: nada carregado antes foi invalidado.
        assert workspace.owner_id is not None


@pytest.mark.asyncio
async def test_agentico_only_admin_reaches_only_agentico_modules(client: AsyncClient) -> None:
    """Admin com "Apenas Agêntico" usa o Agêntico e recebe 403 no Console, usuários, chaves, módulos e Pessoas."""
    # Mesma lista de AGENTICO_MODULES em apps/web/src/features/workspaces/accessScope.ts
    agentico_modules = [
        "dev-tasks",
        "solicitations",
        "projects",
        "ai-assistants",
        "ai-prompts",
        "ai-providers",
        "ai-chat",
        "skills",
        "knowledge",
        "mcp",
    ]
    password = "Password123!"
    owner_email = f"agt_owner_{uuid.uuid4().hex[:6]}@company.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": password, "full_name": "Agt Owner"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": owner_email, "password": password})
    owner_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    workspace = await client.post("/api/v1/workspaces", json={"name": "Agentico Restrito"}, headers=owner_headers)
    base = f"/api/v1/workspaces/{workspace.json()['id']}"

    agent_email = f"agentico_{uuid.uuid4().hex[:6]}@company.com"
    added = await client.post(
        f"{base}/members",
        headers=owner_headers,
        json={
            "email": agent_email,
            "role": "admin",
            "person_name": "Suporte Agentico",
            "initial_password": password,
            "allowed_modules": agentico_modules,
        },
    )
    assert added.status_code == 201, added.text
    login = await client.post("/api/v1/auth/login", json={"email": agent_email, "password": password})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    for module in (
        "dev-tasks",
        "projects",
        "solicitations",
        "ai-assistants",
        "ai-providers/drivers",
        "skills/articles",
    ):
        response = await client.get(f"{base}/{module}", headers=headers)
        assert response.status_code == 200, (module, response.text)

    for module in ("terminal/sessions", "members", "invites", "roles", "api-keys", "slices", "pessoas/list"):
        response = await client.get(f"{base}/{module}", headers=headers)
        assert response.status_code == 403, (module, response.text)
        assert response.json()["error"] == "MODULE_ACCESS_RESTRICTED", module
