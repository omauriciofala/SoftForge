from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from conftest import TestingSessionLocal
from src.config import settings
from src.core.queue.tasks import record_audit_log_task


@pytest.fixture(autouse=True)
def _isolate_storage_local_dir(tmp_path: Path, monkeypatch: Any) -> Iterator[None]:
    """Isola STORAGE_LOCAL_DIR em diretório temporário para nunca gravar em /var/repo/ nos testes."""
    isolated = tmp_path / "repo-storage"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))
    yield


async def _register_and_login(
    client: AsyncClient,
    *,
    email: str,
    full_name: str,
) -> tuple[str, dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": full_name},
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}, email


async def _create_workspace_and_add_member(
    client: AsyncClient,
    owner_headers: dict[str, str],
    member_email: str,
    member_headers: dict[str, str],
    member_role: str = "member",
) -> str:
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": f"WS Profile {uuid.uuid4().hex[:6]}", "slug": f"ws-prof-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    inv = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": member_email, "role": member_role},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    token = inv.json()["token"]

    accept_res = await client.post(
        "/api/v1/workspaces/invites/accept",
        json={"token": token},
        headers=member_headers,
    )
    assert accept_res.status_code == 200
    return ws_id


@pytest.mark.asyncio
async def test_profile_feed_crud_attachments_likes_comments_and_svg_block(
    client: AsyncClient,
) -> None:
    """Valida upload seguro (bloqueando SVG), CRUD de posts, anexos no Storage, curtidas e comentários."""
    owner_id, owner_headers, _ = await _register_and_login(
        client,
        email=f"feed_owner_{uuid.uuid4().hex[:6]}@softforge.com",
        full_name="Maurício Campos",
    )
    member_id, member_headers, member_email = await _register_and_login(
        client,
        email=f"feed_member_{uuid.uuid4().hex[:6]}@softforge.com",
        full_name="Ana Paula",
    )
    ws_id = await _create_workspace_and_add_member(
        client, owner_headers, member_email, member_headers, "member"
    )

    # Atualiza cargo/departamento do autor para verificar serialização enriquecida no feed
    await client.patch(
        "/api/v1/auth/me",
        headers=owner_headers,
        json={"job_title": "Arquiteto de Produto", "department": "Engenharia", "bio": "Construindo o framework."},
    )

    # 1. Upload de SVG deve ser bloqueado (HTTP 400)
    svg_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/attachments",
        headers=owner_headers,
        files={"file": ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
    )
    assert svg_resp.status_code == 400
    assert svg_resp.json()["error"] == "UNSUPPORTED_FEED_ATTACHMENT_TYPE"

    # 2. Upload de PNG válido armazena no Storage e retorna download URL
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/attachments",
        headers=owner_headers,
        files={"file": ("sprint.png", png_bytes, "image/png")},
    )
    assert up_resp.status_code == 201
    att_data = up_resp.json()
    assert att_data["file_name"] == "sprint.png"
    assert att_data["mime_type"] == "image/png"
    storage_file_id = att_data["storage_file_id"]

    # 3. Criar post público no workspace com anexo
    post_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts",
        headers=owner_headers,
        json={
            "content": "Nova entrega da sprint disponível!",
            "visibility": "workspace",
            "attachment_file_ids": [storage_file_id],
        },
    )
    assert post_resp.status_code == 201
    post = post_resp.json()
    post_id = post["id"]
    assert post["author"]["id"] == owner_id
    assert post["author"]["job_title"] == "Arquiteto de Produto"
    assert post["author"]["department"] == "Engenharia"
    assert len(post["attachments"]) == 1
    assert post["attachments"][0]["storage_file_id"] == storage_file_id

    # 4. Editar publicação própria
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}",
        headers=owner_headers,
        json={"content": "Nova entrega da sprint validada!"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["content"] == "Nova entrega da sprint validada!"

    # Membro terceiro não pode editar post alheio
    forbid_edit = await client.patch(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}",
        headers=member_headers,
        json={"content": "Tentativa"},
    )
    assert forbid_edit.status_code == 403

    # 5. Toggle idempotente de curtida pelo membro
    like_on = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}/like",
        headers=member_headers,
    )
    assert like_on.status_code == 200
    assert like_on.json() == {"post_id": post_id, "liked": True, "likes_count": 1}

    like_off = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}/like",
        headers=member_headers,
    )
    assert like_off.status_code == 200
    assert like_off.json() == {"post_id": post_id, "liked": False, "likes_count": 0}

    # Reativa curtida e cria comentário
    await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}/like",
        headers=member_headers,
    )
    cmt_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}/comments",
        headers=member_headers,
        json={"content": "Excelente evolução!"},
    )
    assert cmt_resp.status_code == 201
    cmt = cmt_resp.json()
    assert cmt["author"]["id"] == member_id
    assert cmt["can_delete"] is True

    # Lista feed próprio confirma like + comentário
    feed_after = await client.get(
        f"/api/v1/workspaces/{ws_id}/profile/feed?source=posts",
        headers=owner_headers,
    )
    assert feed_after.status_code == 200
    entry_post = feed_after.json()["items"][0]["post"]
    assert entry_post["likes_count"] == 1
    assert entry_post["comments_count"] == 1
    assert entry_post["comments"][0]["content"] == "Excelente evolução!"

    # Exclui comentário e publicação
    del_cmt = await client.delete(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}/comments/{cmt['id']}",
        headers=member_headers,
    )
    assert del_cmt.status_code == 204

    del_post = await client.delete(
        f"/api/v1/workspaces/{ws_id}/profile/feed/posts/{post_id}",
        headers=owner_headers,
    )
    assert del_post.status_code == 204


@pytest.mark.asyncio
async def test_profile_feed_hybrid_activity_and_intranet_privacy_and_isolation(
    client: AsyncClient,
) -> None:
    """
    Valida:
    1. Feed híbrido (source=all|posts|activity) para papel MEMBER sem exigir ADMIN,
       retornando apenas atividades próprias do AuditLog.
    2. Intranet multi-usuário (?user_id=<outro>): exibe somente posts 'workspace',
       ocultando posts 'private' e atividades privadas.
    3. Isolamento multi-tenant entre Workspace A e Workspace B.
    """
    owner_id, owner_headers, owner_email = await _register_and_login(
        client,
        email=f"intra_owner_{uuid.uuid4().hex[:6]}@softforge.com",
        full_name="Owner Intranet",
    )
    member_id, member_headers, member_email = await _register_and_login(
        client,
        email=f"intra_member_{uuid.uuid4().hex[:6]}@softforge.com",
        full_name="Colaborador Membro",
    )
    outsider_id, outsider_headers, _ = await _register_and_login(
        client,
        email=f"intra_outsider_{uuid.uuid4().hex[:6]}@softforge.com",
        full_name="Usuário Outro Tenant",
    )

    ws_a = await _create_workspace_and_add_member(
        client, owner_headers, member_email, member_headers, "member"
    )

    # Cria Workspace B isolado para o outsider
    ws_b_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WS B Isolado", "slug": f"ws-b-{uuid.uuid4().hex[:6]}"},
        headers=outsider_headers,
    )
    assert ws_b_resp.status_code == 201
    ws_b = ws_b_resp.json()["id"]

    # Member cria 1 post 'workspace' e 1 post 'private' em WS A
    pub_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/profile/feed/posts",
        headers=member_headers,
        json={"content": "Atualização visível na Intranet", "visibility": "workspace"},
    )
    assert pub_resp.status_code == 201
    priv_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/profile/feed/posts",
        headers=member_headers,
        json={"content": "Anotação privada pessoal", "visibility": "private"},
    )
    assert priv_resp.status_code == 201
    priv_post_id = priv_resp.json()["id"]

    # Registra atividades em AuditLog para member (proprietário do feed) e para owner (outro usuário)
    ctx = {"session_maker": TestingSessionLocal}
    await record_audit_log_task(
        ctx,
        workspace_id=ws_a,
        user_id=member_id,
        user_email=member_email,
        action="auth.profile_update",
        resource_type="user",
        resource_id=member_id,
    )
    await record_audit_log_task(
        ctx,
        workspace_id=ws_a,
        user_id=owner_id,
        user_email=owner_email,
        action="project.created",
        resource_type="project",
        resource_id=str(uuid.uuid4()),
    )

    # 1. Member consulta próprio feed com source=all -> 2 posts + 1 atividade própria (NUNCA a do owner)
    my_all = await client.get(
        f"/api/v1/workspaces/{ws_a}/profile/feed?source=all",
        headers=member_headers,
    )
    assert my_all.status_code == 200
    all_data = my_all.json()
    assert all_data["total_posts"] == 2
    assert all_data["total_activities"] == 1
    assert all_data["total"] == 3
    kinds = {item["kind"] for item in all_data["items"]}
    assert kinds == {"post", "activity"}
    act_items = [i for i in all_data["items"] if i["kind"] == "activity"]
    assert act_items[0]["activity"]["action"] == "auth.profile_update"

    # source=activity para Member funciona mesmo sem role ADMIN
    only_act = await client.get(
        f"/api/v1/workspaces/{ws_a}/profile/feed?source=activity",
        headers=member_headers,
    )
    assert only_act.status_code == 200
    assert only_act.json()["total"] == 1

    # 2. Owner consulta feed do Member via ?user_id=<member_id> (Intranet):
    # vê somente o post 'workspace' e 0 atividades privadas; e não pode curtir o post 'private'
    other_feed = await client.get(
        f"/api/v1/workspaces/{ws_a}/profile/feed?source=all&user_id={member_id}",
        headers=owner_headers,
    )
    assert other_feed.status_code == 200
    other_data = other_feed.json()
    assert other_data["total_posts"] == 1
    assert other_data["total_activities"] == 0
    assert other_data["items"][0]["post"]["content"] == "Atualização visível na Intranet"

    priv_like_attempt = await client.post(
        f"/api/v1/workspaces/{ws_a}/profile/feed/posts/{priv_post_id}/like",
        headers=owner_headers,
    )
    assert priv_like_attempt.status_code == 404

    # 3. Isolamento multi-tenant: outsider não acessa WS A (403) e em WS B não vê nenhum post de WS A
    cross_ws = await client.get(
        f"/api/v1/workspaces/{ws_a}/profile/feed",
        headers=outsider_headers,
    )
    assert cross_ws.status_code == 403

    ws_b_feed = await client.get(
        f"/api/v1/workspaces/{ws_b}/profile/feed?user_id={member_id}",
        headers=outsider_headers,
    )
    assert ws_b_feed.status_code == 404
