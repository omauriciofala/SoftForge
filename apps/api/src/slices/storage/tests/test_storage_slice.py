import struct
import uuid
import zlib

import pytest
from httpx import AsyncClient


def _make_png(width: int, height: int, rgb: tuple[int, int, int] = (37, 99, 235)) -> bytes:
    """Gera um PNG válido em memória com as dimensões solicitadas."""
    raw_rows = b""
    row_bytes = bytes([0] + list(rgb) * width)
    for _ in range(height):
        raw_rows += row_bytes

    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


@pytest.mark.asyncio
async def test_storage_upload_download_and_delete_flow(client: AsyncClient) -> None:
    """Valida ciclo completo de upload, download, listagem e exclusão de arquivos no workspace."""
    # 1. Usuário cria conta e workspace
    email = f"storage_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Storage User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Storage Workspace", "slug": f"storage-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    # 2. Upload de arquivo binário / texto
    file_bytes = b"SoftForge AI Framework - Storage Vertical Slice Content"
    upload_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/storage/upload",
        files={"file": ("relatorio_arquitetura.txt", file_bytes, "text/plain")},
        headers=headers,
    )
    assert upload_resp.status_code == 201
    file_data = upload_resp.json()
    assert file_data["filename"] == "relatorio_arquitetura.txt"
    assert file_data["file_size_bytes"] == len(file_bytes)
    assert "download_url" in file_data
    assert file_data["checksum_sha256"] is not None
    file_id = file_data["id"]

    # 3. Listagem de arquivos do workspace
    list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/storage/files",
        headers=headers,
    )
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] >= 1
    assert list_data["total_bytes"] >= len(file_bytes)
    assert any(f["id"] == file_id for f in list_data["items"])

    # 4. Download autenticado do arquivo
    download_resp = await client.get(
        f"/api/v1/storage/files/{file_id}/download",
        headers=headers,
    )
    assert download_resp.status_code == 200
    assert download_resp.content == file_bytes
    assert "text/plain" in download_resp.headers["content-type"]

    # 5. Exclusão do arquivo
    del_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/storage/files/{file_id}",
        headers=headers,
    )
    assert del_resp.status_code == 204

    # 6. Nova tentativa de download deve retornar 404
    after_del_resp = await client.get(
        f"/api/v1/storage/files/{file_id}/download",
        headers=headers,
    )
    assert after_del_resp.status_code == 404


@pytest.mark.asyncio
async def test_storage_tenant_isolation(client: AsyncClient) -> None:
    """Garante que usuários de outros workspaces não conseguem baixar arquivos privados."""
    # 1. Cria Workspace 1 com Usuário 1
    u1_email = f"user1_{uuid.uuid4().hex[:6]}@tenant1.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": u1_email, "password": "Password123!", "full_name": "Tenant 1 User"},
    )
    u1_login = await client.post(
        "/api/v1/auth/login",
        json={"email": u1_email, "password": "Password123!"},
    )
    u1_headers = {"Authorization": f"Bearer {u1_login.json()['access_token']}"}

    ws1_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Tenant 1 Workspace", "slug": f"t1-{uuid.uuid4().hex[:6]}"},
        headers=u1_headers,
    )
    ws1_id = ws1_resp.json()["id"]

    # 2. Upload de arquivo confidencial no Workspace 1
    secret_bytes = b"TOP SECRET FINANCIAL REPORT"
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws1_id}/storage/upload",
        files={"file": ("confidencial.txt", secret_bytes, "text/plain")},
        headers=u1_headers,
    )
    file_id = up_resp.json()["id"]

    # 3. Cria Workspace 2 com Usuário 2
    u2_email = f"user2_{uuid.uuid4().hex[:6]}@tenant2.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": u2_email, "password": "Password123!", "full_name": "Tenant 2 User"},
    )
    u2_login = await client.post(
        "/api/v1/auth/login",
        json={"email": u2_email, "password": "Password123!"},
    )
    u2_headers = {"Authorization": f"Bearer {u2_login.json()['access_token']}"}

    # 4. Usuário 2 tenta baixar arquivo do Workspace 1 (deve receber 403 Forbidden)
    forbidden_resp = await client.get(
        f"/api/v1/storage/files/{file_id}/download",
        headers=u2_headers,
    )
    assert forbidden_resp.status_code == 403
    assert "não possui autorização" in forbidden_resp.json()["message"]


@pytest.mark.asyncio
async def test_avatar_upload_updates_user_profile(client: AsyncClient) -> None:
    """Valida upload de avatar de usuário, atualização do perfil e acesso público anônimo ao arquivo."""
    # 1. Cria usuário
    email = f"avatar_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Avatar User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    # 2. Upload de avatar
    avatar_bytes = _make_png(48, 48)
    avatar_resp = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("profile.png", avatar_bytes, "image/png")},
        headers=headers,
    )
    assert avatar_resp.status_code == 200
    avatar_data = avatar_resp.json()
    assert "avatar_url" in avatar_data
    avatar_url = avatar_data["avatar_url"]

    # 3. Consulta perfil do usuário (/auth/me) e valida avatar_url atualizado
    me_resp = await client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["avatar_url"] == avatar_url

    # 4. Acesso público real (limpando cookies do cliente HTTP para simular navegador anônimo)
    client.cookies.clear()
    public_avatar_resp = await client.get(avatar_url)
    assert public_avatar_resp.status_code == 200
    assert public_avatar_resp.content == avatar_bytes


@pytest.mark.asyncio
async def test_polymorphic_attachment_filters_and_metadata_patch(client: AsyncClient) -> None:
    """Valida vínculo polimórfico (entity_type + entity_id), filtros e edição de metadados via PATCH."""
    email = f"poly_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Poly User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Poly Workspace", "slug": f"poly-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    # Upload vinculado ao módulo 'project'
    up_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/storage/upload",
        files={"file": ("planta_rede.pdf", b"%PDF-1.4 fake content", "application/pdf")},
        data={
            "entity_type": "project",
            "entity_id": "proj-alpha-01",
            "category": "evidencia",
            "description": "Planta executiva da CTO-01",
            "tags": "fibra,cto,rede",
            "metadata_json": '{"lote": "L1", "fusoes": 12}',
        },
        headers=headers,
    )
    assert up_resp.status_code == 201
    uploaded = up_resp.json()
    file_id = uploaded["id"]
    assert uploaded["entity_type"] == "project"
    assert uploaded["entity_id"] == "proj-alpha-01"
    assert uploaded["category"] == "evidencia"
    assert uploaded["description"] == "Planta executiva da CTO-01"
    assert uploaded["tags"] == ["fibra", "cto", "rede"]
    assert uploaded["metadata_json"]["fusoes"] == 12

    # Filtro por entity_type + entity_id
    filter_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/storage/files",
        params={"entity_type": "project", "entity_id": "proj-alpha-01"},
        headers=headers,
    )
    assert filter_resp.status_code == 200
    assert filter_resp.json()["total"] == 1

    # Filtro de outro entity_id deve retornar 0
    empty_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/storage/files",
        params={"entity_type": "project", "entity_id": "proj-inexistente"},
        headers=headers,
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["total"] == 0

    # Atualização via PATCH
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/storage/files/{file_id}",
        json={
            "category": "contrato",
            "description": "Planta revisada v2",
            "tags": ["aprovado", "v2"],
            "is_public": True,
        },
        headers=headers,
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["category"] == "contrato"
    assert patched["description"] == "Planta revisada v2"
    assert patched["tags"] == ["aprovado", "v2"]
    assert patched["is_public"] is True


@pytest.mark.asyncio
async def test_image_dimensions_thumbnail_and_crop_content_replacement(client: AsyncClient) -> None:
    """Valida extração de dimensões (width/height), miniatura WebP e substituição binária pós-Crop."""
    email = f"img_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Image User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Image Workspace", "slug": f"img-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    # 1. Upload de imagem PNG 64x32
    png_64x32 = _make_png(64, 32, (16, 185, 129))
    up_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/storage/upload",
        files={"file": ("evidencia_campo.png", png_64x32, "image/png")},
        data={"entity_type": "dev_task", "entity_id": "task-99", "category": "evidencia"},
        headers=headers,
    )
    assert up_resp.status_code == 201
    img_data = up_resp.json()
    file_id = img_data["id"]
    original_checksum = img_data["checksum_sha256"]
    assert img_data["width"] == 64
    assert img_data["height"] == 32
    assert img_data["thumbnail_url"] is not None

    # 2. Download da miniatura
    thumb_resp = await client.get(
        f"/api/v1/storage/files/{file_id}/thumbnail",
        headers=headers,
    )
    assert thumb_resp.status_code == 200
    assert len(thumb_resp.content) > 0

    # 3. Simula Crop para 32x16 via PUT .../content
    png_32x16 = _make_png(32, 16, (239, 68, 68))
    crop_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/storage/files/{file_id}/content",
        files={"file": ("evidencia_campo_crop.png", png_32x16, "image/png")},
        headers=headers,
    )
    assert crop_resp.status_code == 200
    cropped = crop_resp.json()
    assert cropped["width"] == 32
    assert cropped["height"] == 16
    assert cropped["checksum_sha256"] != original_checksum
    assert f"?v={cropped['checksum_sha256'][:8]}" in cropped["download_url"]
