import uuid
from datetime import UTC, datetime, timedelta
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


async def _setup_rbac_workspace(
    client: AsyncClient,
) -> tuple[str, dict[str, str], dict[str, str], dict[str, str]]:
    _, owner_headers = await _register_and_login(client, "fav_owner", "Owner Fav")
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Favoritos", "slug": f"ws-fav-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    member_email, member_headers = await _register_and_login(client, "fav_member", "Member Fav")
    add_member = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": member_email, "role": "member"},
        headers=owner_headers,
    )
    assert add_member.status_code in (200, 201)

    viewer_email, viewer_headers = await _register_and_login(client, "fav_viewer", "Viewer Fav")
    add_viewer = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": viewer_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert add_viewer.status_code in (200, 201)

    return ws_id, owner_headers, member_headers, viewer_headers


@pytest.mark.asyncio
async def test_favorite_folders_crud_rbac_and_strict_typing(client: AsyncClient) -> None:
    """
    Valida LX6-28B (ORM, CRUD, RBAC e Tipagem Estrita):
    1. Aderência ORM x banco para conversa_favorite_folders e favorite_folder_id.
    2. ADMIN/OWNER cria, renomeia e exclui pastas; unicidade case-insensitive retorna 409.
    3. MEMBER pode vincular/desvincular chats, mas recebe 403 ao tentar criar/renomear/excluir pastas.
    4. VIEWER é somente leitura (200 no summary/list, 403 nas mutações).
    5. Tipagem estrita rejeita grupo em pasta contact e contato em pasta group (400 FAVORITE_FOLDER_TYPE_MISMATCH).
    """
    import src.core.database as core_db

    async with core_db.engine.connect() as conn:
        def _inspect_schema(sync_conn: Any) -> tuple[set[str], set[str], set[str]]:
            insp = sa_inspect(sync_conn)
            tables = set(insp.get_table_names())
            c_cols = {c["name"] for c in insp.get_columns("conversa_contacts")}
            g_cols = {c["name"] for c in insp.get_columns("conversa_whatsapp_groups")}
            return tables, c_cols, g_cols

        tables, c_cols, g_cols = await conn.run_sync(_inspect_schema)

    assert "conversa_favorite_folders" in tables
    assert "favorite_folder_id" in c_cols
    assert "favorite_folder_id" in g_cols

    ws_id, owner_h, member_h, viewer_h = await _setup_rbac_workspace(client)

    # Criar pastas tipadas (ADMIN/OWNER)
    f_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
        json={"name": "Grupos VIP", "target_type": "group"},
        headers=owner_h,
    )
    assert f_grp.status_code == 201
    grp_folder_id = f_grp.json()["id"]

    f_ct = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
        json={"name": "Clientes Prioritários", "target_type": "contact"},
        headers=owner_h,
    )
    assert f_ct.status_code == 201
    ct_folder_id = f_ct.json()["id"]

    # Unicidade case-insensitive -> 409
    dup_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
        json={"name": "grupos vip", "target_type": "contact"},
        headers=owner_h,
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"] == "FAVORITE_FOLDER_NAME_EXISTS"

    # RBAC: MEMBER não pode criar, renomear nem excluir pasta
    m_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
        json={"name": "Proibido Member", "target_type": "group"},
        headers=member_h,
    )
    assert m_create.status_code == 403
    m_patch = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}",
        json={"name": "Tentativa"},
        headers=member_h,
    )
    assert m_patch.status_code == 403
    m_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}",
        headers=member_h,
    )
    assert m_del.status_code == 403

    # Criar um grupo e um contato como OWNER/MEMBER
    grp = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            json={
                "group_jid": "120363700001@g.us",
                "instance_name": "inst-fav",
                "subject": "Obra Alpha",
                "participant_count": 4,
            },
            headers=member_h,
        )
    ).json()
    contact = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/contacts",
            json={
                "channel": "whatsapp",
                "wa_identity": "5511999991234@s.whatsapp.net",
                "phone": "5511999991234",
                "name": "Paula VIP",
            },
            headers=member_h,
        )
    ).json()

    # VIEWER não pode vincular item nem criar pasta, mas pode ler
    v_assign = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}/items",
        json={"item_id": grp["id"]},
        headers=viewer_h,
    )
    assert v_assign.status_code == 403
    v_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/sidebar-summary",
        headers=viewer_h,
    )
    assert v_list.status_code == 200
    assert len(v_list.json()["folders"]) == 2

    # Tipagem estrita: contato em pasta de grupos e grupo em pasta de contatos -> 400
    wrong_ct_in_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}/items",
        json={"item_id": contact["id"]},
        headers=member_h,
    )
    assert wrong_ct_in_grp.status_code == 400
    assert wrong_ct_in_grp.json()["error"] == "FAVORITE_FOLDER_TYPE_MISMATCH"

    wrong_grp_in_ct = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{ct_folder_id}/items",
        json={"item_id": grp["id"]},
        headers=member_h,
    )
    assert wrong_grp_in_ct.status_code == 400
    assert wrong_grp_in_ct.json()["error"] == "FAVORITE_FOLDER_TYPE_MISMATCH"

    wrong_patch_grp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp['id']}",
        json={"favorite_folder_id": ct_folder_id},
        headers=member_h,
    )
    assert wrong_patch_grp.status_code == 400
    assert wrong_patch_grp.json()["error"] == "FAVORITE_FOLDER_TYPE_MISMATCH"

    wrong_patch_ct = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{contact['id']}",
        json={"favorite_folder_id": grp_folder_id},
        headers=member_h,
    )
    assert wrong_patch_ct.status_code == 400
    assert wrong_patch_ct.json()["error"] == "FAVORITE_FOLDER_TYPE_MISMATCH"

    # MEMBER vincula corretamente e ADMIN renomeia pasta
    ok_assign_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}/items",
        json={"item_id": grp["id"]},
        headers=member_h,
    )
    assert ok_assign_grp.status_code == 200
    assert ok_assign_grp.json()["items_count"] == 1

    ren_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder_id}",
        json={"name": "Obras VIP"},
        headers=owner_h,
    )
    assert ren_resp.status_code == 200
    assert ren_resp.json()["name"] == "Obras VIP"


@pytest.mark.asyncio
async def test_favorite_groups_and_contacts_lifecycle_and_sidebar_badges(
    client: AsyncClient,
) -> None:
    """
    Valida LX6-28B (Regras de Negócio & Contadores):
    1. Grupo favoritado sai de GET /groups padrão, força is_monitored=True, rejeita Encerrar (400) e é isento de 72h.
    2. Excluir pasta devolve grupo para GET /groups sem perder histórico de mensagens.
    3. Contato favoritado permanece na Inbox quando aberto, aparece em /favorites/folders/{id}/contacts
       mesmo sem thread ou encerrado, e reabre automaticamente em inbound ou POST /conversa/threads.
    4. sidebar-summary soma corretamente inbox_unread_count, groups_unread_count (não favoritados) e pastas.
    """
    from sqlalchemy import update

    import src.core.database as core_db
    from src.slices.conversa.models import ConversaWhatsAppGroup
    from src.slices.conversa.service import auto_resolve_inactive_conversations

    ws_id, owner_h, member_h, _ = await _setup_rbac_workspace(client)

    grp_folder = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
            json={"name": "Equipes Fixas", "target_type": "group"},
            headers=owner_h,
        )
    ).json()
    ct_folder = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders",
            json={"name": "Diretoria", "target_type": "contact"},
            headers=owner_h,
        )
    ).json()

    # Criar 2 grupos: um arquivado que será favoritado, e um comum que será auto-arquivado após 72h
    grp_fav = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            json={
                "group_jid": "120363700010@g.us",
                "instance_name": "inst-1",
                "subject": "Grupo Fixo Favorito",
                "participant_count": 6,
                "is_monitored": False,
            },
            headers=member_h,
        )
    ).json()
    grp_common = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            json={
                "group_jid": "120363700011@g.us",
                "instance_name": "inst-1",
                "subject": "Grupo Temporário Comum",
                "participant_count": 3,
                "is_monitored": True,
            },
            headers=member_h,
        )
    ).json()

    # Mensagens inbound para gerar unread_count em ambos
    for gid, body in ((grp_fav["id"], "Bom dia equipe fixa"), (grp_common["id"], "Dúvida pontual")):
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
            json={
                "sender_jid": "5511977771111@s.whatsapp.net",
                "sender_name": "Cliente Grupo",
                "direction": "inbound",
                "message_type": "text",
                "body": body,
            },
            headers=member_h,
        )

    # Favoritar grp_fav -> força is_monitored=True e remove de GET /groups padrão
    fav_patch = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp_fav['id']}",
        json={"favorite_folder_id": grp_folder["id"]},
        headers=member_h,
    )
    assert fav_patch.status_code == 200
    assert fav_patch.json()["is_monitored"] is True
    assert fav_patch.json()["favorite_folder_id"] == grp_folder["id"]
    assert fav_patch.json()["favorite_folder_name"] == "Equipes Fixas"

    default_groups = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups", headers=member_h)
    ).json()
    assert [g["id"] for g in default_groups] == [grp_common["id"]]

    folder_groups = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups?favorite_folder_id={grp_folder['id']}",
            headers=member_h,
        )
    ).json()
    assert [g["id"] for g in folder_groups] == [grp_fav["id"]]

    all_groups = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups?include_favorites=true",
            headers=member_h,
        )
    ).json()
    assert {g["id"] for g in all_groups} == {grp_fav["id"], grp_common["id"]}

    # Bloqueio de Encerrar em grupo favoritado
    close_fav = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp_fav['id']}",
        json={"is_monitored": False},
        headers=member_h,
    )
    assert close_fav.status_code == 400
    assert close_fav.json()["error"] == "FAVORITE_GROUP_CANNOT_CLOSE"

    # Criar contato sem thread ainda e vincular à pasta Diretoria
    ct_no_thread = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/contacts",
            json={
                "channel": "whatsapp",
                "wa_identity": "5511944440000@s.whatsapp.net",
                "phone": "5511944440000",
                "name": "Contato Sem Thread",
            },
            headers=member_h,
        )
    ).json()
    await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{ct_folder['id']}/items",
        json={"item_id": ct_no_thread["id"]},
        headers=member_h,
    )

    # Criar contato com inbound (unread=2) e favoritar
    for txt in ("Primeira pendência", "Segunda pendência"):
        inb = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/inbound",
            json={
                "channel": "whatsapp",
                "wa_identity": "5511933330000@s.whatsapp.net",
                "phone": "5511933330000",
                "profile_name": "Diretor João",
                "body": txt,
            },
            headers=member_h,
        )
        assert inb.status_code == 201

    threads_open = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open", headers=member_h)
    ).json()
    assert len(threads_open) == 1
    joao_thread_id = threads_open[0]["id"]
    joao_contact_id = threads_open[0]["contact_id"]

    await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{joao_contact_id}",
        json={"favorite_folder_id": ct_folder["id"]},
        headers=member_h,
    )

    # Conferir sidebar-summary: inbox=2, groups=1 (apenas grp_common), pasta grupo=1, pasta contato=2
    summary = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/favorites/sidebar-summary",
            headers=member_h,
        )
    ).json()
    assert summary["inbox_unread_count"] == 2
    assert summary["groups_unread_count"] == 1
    by_folder = {f["id"]: f for f in summary["folders"]}
    assert by_folder[grp_folder["id"]]["items_count"] == 1
    assert by_folder[grp_folder["id"]]["unread_count"] == 1
    assert by_folder[ct_folder["id"]]["items_count"] == 2
    assert by_folder[ct_folder["id"]]["unread_count"] == 2

    # Encerrar thread de Diretor João -> sai da Inbox aberta, mas continua em /favorites/folders/{id}/contacts
    close_joao = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{joao_thread_id}",
        json={"status": "resolved", "mark_as_read": True},
        headers=member_h,
    )
    assert close_joao.status_code == 200
    assert close_joao.json()["contact_favorite_folder_id"] == ct_folder["id"]

    inbox_after_close = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open", headers=member_h)
    ).json()
    assert inbox_after_close == []

    fav_contacts = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{ct_folder['id']}/contacts",
            headers=member_h,
        )
    ).json()
    by_cid = {c["contact_id"]: c for c in fav_contacts}
    assert by_cid[ct_no_thread["id"]]["status"] == "none"
    assert by_cid[ct_no_thread["id"]]["thread_id"] is None
    assert by_cid[joao_contact_id]["status"] == "resolved"
    assert by_cid[joao_contact_id]["thread_id"] == joao_thread_id

    # Reabertura automática ao iniciar sessão pela pasta de Favoritos
    reopen_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": joao_contact_id, "channel": "whatsapp"},
        headers=member_h,
    )
    assert reopen_resp.status_code == 201
    new_joao_tid = reopen_resp.json()["id"]
    assert new_joao_tid != joao_thread_id

    inbox_after_reopen = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open", headers=member_h)
    ).json()
    assert [t["id"] for t in inbox_after_reopen] == [new_joao_tid]

    # Auto-resolve de 72h arquiva grupo comum e mantém grupo favoritado vivo
    stale_dt = datetime.now(UTC) - timedelta(hours=80)
    async with core_db.AsyncSessionLocal() as db_sess:
        await db_sess.execute(
            update(ConversaWhatsAppGroup)
            .where(ConversaWhatsAppGroup.id.in_([uuid.UUID(grp_fav["id"]), uuid.UUID(grp_common["id"])]))
            .values(last_message_at=stale_dt)
        )
        await db_sess.commit()
        res_auto = await auto_resolve_inactive_conversations(
            db_sess, workspace_id=uuid.UUID(ws_id), inactivity_hours=72, commit=True
        )
        assert res_auto["resolved_groups"] == 1

    # Excluir pasta de grupos devolve grp_fav para /groups e preserva mensagens
    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/favorites/folders/{grp_folder['id']}",
        headers=owner_h,
    )
    assert del_resp.status_code == 204

    groups_after_del = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups", headers=member_h)
    ).json()
    fav_after_del = next(g for g in groups_after_del if g["id"] == grp_fav["id"])
    assert fav_after_del["favorite_folder_id"] is None
    assert fav_after_del["is_monitored"] is True

    msgs_preserved = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp_fav['id']}/messages",
            headers=member_h,
        )
    ).json()
    assert any(m["body"] == "Bom dia equipe fixa" for m in msgs_preserved)
