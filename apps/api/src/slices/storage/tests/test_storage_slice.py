import io
import struct
import uuid
import zipfile
import zlib

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.slices.auth.models import User
from src.slices.storage.core_io import resolve_local_storage_file_path
from src.slices.storage.models import StoredFile


@pytest.fixture(autouse=True)
def _isolate_storage_local_dir(
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Isola STORAGE_LOCAL_DIR em tmp_path para nunca poluir /var/repo/ durante o pytest."""
    isolated = tmp_path / "isolated_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))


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

    ws_slug = f"storage-ws-{uuid.uuid4().hex[:6]}"
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Storage Workspace", "slug": ws_slug},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    # 2. Upload de arquivo binário / texto (deve usar layout imutável ws/<slug>/AAAA/MM/<ARQ-XXXX>_<nome>)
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
    assert file_data["storage_tier"] == "local"
    file_id = file_data["id"]
    file_code = file_data["code"]
    assert file_code.startswith("ARQ-")
    import re as _re
    assert _re.search(
        rf"/ws/{_re.escape(ws_slug)}/\d{{4}}/\d{{2}}/{_re.escape(file_code)}_relatorio_arquitetura\.txt$",
        file_data["host_file_path"],
    )
    assert f"/workspaces/{workspace_id}/" not in file_data["host_file_path"]

    # 2b. Alteração do slug do workspace via PATCH realoca o caminho físico para ws/<novo_slug>/AAAA/MM/...
    new_slug = f"rdp-{uuid.uuid4().hex[:4]}"
    patch_ws = await client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"slug": new_slug},
        headers=headers,
    )
    assert patch_ws.status_code == 200
    assert patch_ws.json()["slug"] == new_slug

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


@pytest.mark.asyncio
async def test_filebrowser_quantum_folders_acls_text_editor_zip_and_shares(
    client: AsyncClient,
) -> None:
    """Valida pastas hierárquicas, ACLs, editor de texto integrado, download .ZIP, lixeira e links externos."""
    email = f"fb_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "FileBrowser Admin"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "FB Workspace", "slug": f"fb-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    # 1. Cria pasta compartilhada e subpasta
    folder_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/folders",
        json={
            "name": "Engenharia",
            "scope": "shared",
            "color": "emerald",
            "description": "Documentos de engenharia",
        },
        headers=headers,
    )
    assert folder_resp.status_code == 201
    folder_id = folder_resp.json()["id"]

    # 2. Atualiza ACL da pasta
    acl_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/storage/folders/{folder_id}",
        json={
            "acl_rules": {
                "inherit": True,
                "roles": {
                    "viewer": {"can_view": True, "can_upload": False, "can_delete": False},
                },
            }
        },
        headers=headers,
    )
    assert acl_resp.status_code == 200
    assert acl_resp.json()["acl_rules"]["roles"]["viewer"]["can_view"] is True

    # 3. Cria arquivo Markdown dentro da pasta via Editor Integrado
    txt_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/files/text",
        json={
            "filename": "manual-operacional.md",
            "content": "# Manual Operacional\nVersão 1",
            "folder_id": folder_id,
            "scope": "shared",
        },
        headers=headers,
    )
    assert txt_create.status_code == 201
    file_id = txt_create.json()["id"]
    assert txt_create.json()["is_text_editable"] is True

    # 4. Lê e edita o arquivo pelo Editor Integrado
    txt_read = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/text",
        headers=headers,
    )
    assert txt_read.status_code == 200
    assert "Versão 1" in txt_read.json()["content"]

    txt_upd = await client.put(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/text",
        json={"filename": "manual-operacional.md", "content": "# Manual Operacional\nVersão 2 Atualizada"},
        headers=headers,
    )
    assert txt_upd.status_code == 200

    # 5. Navega no Explorer dentro da pasta Engenharia
    exp_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": folder_id},
        headers=headers,
    )
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["current_folder"]["id"] == folder_id
    assert len(exp_data["files"]) == 1
    assert exp_data["files"][0]["id"] == file_id

    # 6. Baixa a pasta inteira como pacote .ZIP
    zip_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/zip",
        json={"file_ids": [], "folder_ids": [folder_id], "archive_name": "engenharia.zip"},
        headers=headers,
    )
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"
    assert len(zip_resp.content) > 20

    # 7. Cria Link Público de Compartilhamento protegido por senha
    share_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/shares",
        json={
            "file_id": file_id,
            "title": "Manual Público",
            "password": "segredo123",
            "expires_in_hours": 24,
            "max_downloads": 3,
        },
        headers=headers,
    )
    assert share_resp.status_code == 201
    share_token = share_resp.json()["token"]
    assert share_resp.json()["has_password"] is True

    # Metadados públicos do link
    pub_info = await client.get(f"/api/v1/storage/share/{share_token}")
    assert pub_info.status_code == 200
    assert pub_info.json()["has_password"] is True

    # Tentativa sem senha deve retornar 403
    bad_dl = await client.get(f"/api/v1/storage/share/{share_token}/download")
    assert bad_dl.status_code == 403

    # Download com a senha correta deve retornar 200 e o conteúdo atualizado
    ok_dl = await client.get(
        f"/api/v1/storage/share/{share_token}/download",
        params={"password": "segredo123"},
    )
    assert ok_dl.status_code == 200
    assert "Versão 2 Atualizada" in ok_dl.text

    # 8. Move arquivo para a Lixeira e restaura em lote
    trash_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/batch",
        json={"action": "trash", "file_ids": [file_id], "folder_ids": []},
        headers=headers,
    )
    assert trash_resp.status_code == 200
    assert trash_resp.json()["affected_files"] == 1

    restore_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/batch",
        json={"action": "restore", "file_ids": [file_id], "folder_ids": []},
        headers=headers,
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["affected_files"] == 1


@pytest.mark.asyncio
async def test_storage_file_person_links_nn_and_privacy_scope(
    client: AsyncClient,
) -> None:
    """Valida vínculo N:N de documentos (Meus Arquivos e Compartilhados) a Pessoas, filtro por pessoa e privacidade personal vs shared."""
    email_owner = f"doc_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email_owner, "password": "Password123!", "full_name": "Owner User"},
    )
    login_owner = await client.post(
        "/api/v1/auth/login",
        json={"email": email_owner, "password": "Password123!"},
    )
    headers_owner = {"Authorization": f"Bearer {login_owner.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Docs Pessoas WS", "slug": f"docs-pessoas-{uuid.uuid4().hex[:6]}"},
        headers=headers_owner,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    # 1. Cadastra duas pessoas (Cliente PF e Fornecedor PJ)
    p1_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "João da Silva Contratante",
            "person_type": "PF",
            "doc_num": "12345678909",
            "is_customer": True,
        },
        headers=headers_owner,
    )
    assert p1_resp.status_code in (200, 201)
    p1_id = p1_resp.json()["id"]

    p2_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Construtora Alfa LTDA",
            "person_type": "PJ",
            "doc_num": "11222333000181",
            "is_supplier": True,
        },
        headers=headers_owner,
    )
    assert p2_resp.status_code in (200, 201)
    p2_id = p2_resp.json()["id"]

    # 2. Cria um documento em Meus Arquivos (scope="personal")
    doc_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/files/text",
        json={
            "filename": "contrato-prestacao-servicos.md",
            "content": "# Contrato de Prestação de Serviços\nCláusula 1...",
            "scope": "personal",
        },
        headers=headers_owner,
    )
    assert doc_create.status_code == 201
    file_id = doc_create.json()["id"]
    assert doc_create.json()["scope"] == "personal"

    # 3. Vincula o documento simultaneamente às 2 pessoas (N:N) com papéis e validade
    link_resp = await client.put(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/persons",
        json={
            "links": [
                {
                    "person_id": p1_id,
                    "role_label": "Contratante",
                    "expires_at": "2027-12-31",
                },
                {
                    "person_id": p2_id,
                    "role_label": "Contratada",
                    "expires_at": "2027-12-31",
                },
            ]
        },
        headers=headers_owner,
    )
    assert link_resp.status_code == 200
    linked_data = link_resp.json()
    assert linked_data["scope"] == "personal"
    assert len(linked_data["linked_persons"]) == 2
    roles_by_person = {
        lp["person_id"]: (lp["role_label"], lp["expires_at"])
        for lp in linked_data["linked_persons"]
    }
    assert roles_by_person[p1_id] == ("Contratante", "2027-12-31")
    assert roles_by_person[p2_id] == ("Contratada", "2027-12-31")

    # 4. Verifica que o documento permanece em Meus Arquivos (scope=personal) e filtra por person_id
    exp_personal = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "personal", "person_id": p1_id},
        headers=headers_owner,
    )
    assert exp_personal.status_code == 200
    assert any(f["id"] == file_id for f in exp_personal.json()["files"])

    # 5. Verifica que o documento aparece na aba Documentos da Pessoa 1 e da Pessoa 2 para o dono
    p1_files = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/persons/{p1_id}/files",
        headers=headers_owner,
    )
    assert p1_files.status_code == 200
    assert len(p1_files.json()) == 1
    assert p1_files.json()[0]["id"] == file_id

    # 6. Desvincula a Pessoa 2 e confirma que a Pessoa 1 permanece vinculada
    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/persons/{p2_id}",
        headers=headers_owner,
    )
    assert del_resp.status_code == 200
    assert len(del_resp.json()["linked_persons"]) == 1
    assert del_resp.json()["linked_persons"][0]["person_id"] == p1_id


def _make_sample_xlsx_bytes() -> bytes:
    """Gera um arquivo .xlsx (OpenXML ZIP) válido com duas abas, sharedStrings, datas e números."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/workbook.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
              <sheets>
                <sheet name="Inventario_B2B" sheetId="1" r:id="rId1"/>
                <sheet name="Resumo" sheetId="2" r:id="rId2"/>
              </sheets>
            </workbook>""",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>
              <Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/>
            </Relationships>""",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="5" uniqueCount="5">
              <si><t>Codigo</t></si>
              <si><t>Equipamento</t></si>
              <si><t>Quantidade</t></si>
              <si><t>Data Contagem</t></si>
              <si><r><t>ONU </t></r><r><t>Fibra GPON</t></r></si>
            </sst>""",
        )
        zf.writestr(
            "xl/styles.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <cellXfs count="2">
                <xf numFmtId="0"/>
                <xf numFmtId="14"/>
              </cellXfs>
            </styleSheet>""",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <sheetData>
                <row r="1">
                  <c r="A1" t="s"><v>0</v></c>
                  <c r="B1" t="s"><v>1</v></c>
                  <c r="C1" t="s"><v>2</v></c>
                  <c r="D1" t="s"><v>3</v></c>
                </row>
                <row r="2">
                  <c r="A2" t="inlineStr"><is><t>TEC32-P00306</t></is></c>
                  <c r="B2" t="s"><v>4</v></c>
                  <c r="C2" t="n"><v>42.0</v></c>
                  <c r="D2" t="n" s="1"><v>46273</v></c>
                </row>
              </sheetData>
            </worksheet>""",
        )
        zf.writestr(
            "xl/worksheets/sheet2.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <sheetData>
                <row r="1">
                  <c r="A1" t="inlineStr"><is><t>Total Itens</t></is></c>
                  <c r="B1" t="n"><v>42</v></c>
                </row>
              </sheetData>
            </worksheet>""",
        )
    return buf.getvalue()


@pytest.mark.asyncio
async def test_storage_spreadsheet_xlsx_preview_and_upload_preview(
    client: AsyncClient,
) -> None:
    """Valida upload e preview tabular de arquivos .xlsx (salvos em Meus Arquivos e preview em memória)."""
    email = f"xlsx_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Xlsx User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Xlsx Workspace", "slug": f"xlsx-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    xlsx_bytes = _make_sample_xlsx_bytes()
    mime_xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    # 1. Upload para Meus Arquivos (scope=personal)
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        files={"file": ("CONTAGEM_INVENTARIO_B2B.xlsx", xlsx_bytes, mime_xlsx)},
        data={"scope": "personal"},
        headers=headers,
    )
    assert up_resp.status_code == 201
    up_data = up_resp.json()
    file_id = up_data["id"]
    assert up_data["is_spreadsheet_previewable"] is True
    assert up_data["is_text_editable"] is False

    # 2. Preview da planilha armazenada
    prev_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/spreadsheet",
        params={"max_rows": 500},
        headers=headers,
    )
    assert prev_resp.status_code == 200
    prev_data = prev_resp.json()
    assert prev_data["file_id"] == file_id
    assert len(prev_data["sheets"]) == 2

    s1 = prev_data["sheets"][0]
    assert s1["name"] == "Inventario_B2B"
    assert s1["total_rows"] == 2
    assert s1["total_cols"] == 4
    assert s1["truncated"] is False
    assert s1["rows"][0] == ["Codigo", "Equipamento", "Quantidade", "Data Contagem"]
    assert s1["rows"][1] == ["TEC32-P00306", "ONU Fibra GPON", "42", "08/09/2026"]

    s2 = prev_data["sheets"][1]
    assert s2["name"] == "Resumo"
    assert s2["rows"][0] == ["Total Itens", "42"]

    # 3. Preview de truncamento (max_rows=1)
    trunc_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/spreadsheet",
        params={"max_rows": 1},
        headers=headers,
    )
    assert trunc_resp.status_code == 200
    assert trunc_resp.json()["sheets"][0]["truncated"] is True
    assert len(trunc_resp.json()["sheets"][0]["rows"]) == 1

    # 4. Preview em memória antes de salvar (POST .../spreadsheet/preview-upload)
    mem_prev = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/spreadsheet/preview-upload",
        files={"file": ("novo_inventario.xlsx", xlsx_bytes, mime_xlsx)},
        headers=headers,
    )
    assert mem_prev.status_code == 200
    assert mem_prev.json()["sheets"][0]["name"] == "Inventario_B2B"


@pytest.mark.asyncio
async def test_storage_server_repo_explorer_and_crud_operations(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida restrição is_superuser e operações completas (pasta, upload, download streaming, texto, planilha, zip, rename, delete) em Servidor (repo)."""
    monkeypatch.setenv("STORAGE_SERVER_REPO_ROOT", str(tmp_path))

    email = f"repo_admin_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Repo Admin"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Repo Workspace", "slug": f"repo-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    # 0. Owner comum (não superuser) deve receber 403 Forbidden em /storage/repo/*
    denied_exp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/explorer",
        headers=headers,
    )
    assert denied_exp.status_code == 403
    denied_mk = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/repo/folders",
        json={"parent_path": "", "name": "bloqueado"},
        headers=headers,
    )
    assert denied_mk.status_code == 403

    # Promove a superuser da plataforma para validar CRUD completo
    await db_session.execute(update(User).where(User.email == email).values(is_superuser=True))
    await db_session.commit()

    # 1. Cria pasta em /var/repo/
    mk_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/repo/folders",
        json={"parent_path": "", "name": "dev-projeto"},
        headers=headers,
    )
    assert mk_resp.status_code == 201
    assert mk_resp.json()["path"] == "dev-projeto"

    # 2. Cria arquivo de texto dentro de dev-projeto e valida download streaming (FileResponse)
    txt_save = await client.put(
        f"/api/v1/workspaces/{ws_id}/storage/repo/text",
        json={"path": "dev-projeto/README.md", "content": "# Repo Server Test"},
        headers=headers,
    )
    assert txt_save.status_code == 200
    assert txt_save.json()["code"].startswith("REPO-")
    dl_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/download",
        params={"path": "dev-projeto/README.md"},
        headers=headers,
    )
    assert dl_resp.status_code == 200
    assert dl_resp.text == "# Repo Server Test"

    # 3. Faz upload de planilha .xlsx para dev-projeto
    xlsx_bytes = _make_sample_xlsx_bytes()
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/repo/upload",
        data={"path": "dev-projeto"},
        files={
            "file": (
                "planilha_repo.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert up_resp.status_code == 201
    assert up_resp.json()["is_spreadsheet_previewable"] is True

    # 4. Lista o explorer de dev-projeto
    exp_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/explorer",
        params={"path": "dev-projeto"},
        headers=headers,
    )
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["current_path"] == "dev-projeto"
    assert len(exp_data["files"]) == 2

    # 5. Lê preview da planilha direto de /var/repo/
    sheet_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/spreadsheet",
        params={"path": "dev-projeto/planilha_repo.xlsx"},
        headers=headers,
    )
    assert sheet_resp.status_code == 200
    assert sheet_resp.json()["sheets"][0]["name"] == "Inventario_B2B"

    # 6. Renomeia README.md para LEIAME.md
    ren_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/storage/repo/item",
        json={"path": "dev-projeto/README.md", "new_name": "LEIAME.md"},
        headers=headers,
    )
    assert ren_resp.status_code == 200
    assert ren_resp.json()["new_path"] == "dev-projeto/LEIAME.md"

    # 7. Baixa pacote ZIP da pasta
    zip_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/repo/zip",
        json={"paths": ["dev-projeto"], "archive_name": "backup-repo.zip"},
        headers=headers,
    )
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"

    # 8. Bloqueia tentativa de Path Traversal (../)
    bad_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/explorer",
        params={"path": "../../etc"},
        headers=headers,
    )
    assert bad_resp.status_code == 400

    # 9. Exclui o arquivo renomeado
    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/repo/item",
        params={"path": "dev-projeto/LEIAME.md"},
        headers=headers,
    )
    assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_storage_read_bytes_self_healing_from_fallback_repo(
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica que read_bytes auto-recupera arquivos ausentes no diretório primário quando existe cópia íntegra em STORAGE_FALLBACK_DIRS."""
    from src.config import settings
    from src.slices.storage.service import get_local_storage_root, read_bytes

    primary_dir = tmp_path / "primary_uploads"
    fallback_dir = tmp_path / "fallback_repo_uploads"
    primary_dir.mkdir(parents=True, exist_ok=True)
    fallback_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(primary_dir))
    monkeypatch.setenv("STORAGE_FALLBACK_DIRS", str(fallback_dir))

    sample_bytes = _make_sample_xlsx_bytes()
    fallback_file = (
        fallback_dir
        / "workspaces/ws-other/personal/b15358a0-a2cd-4643-9517-c7f2ed74f011_CONTAGEM_INVENTARIO_B2B.xlsx"
    )
    fallback_file.parent.mkdir(parents=True, exist_ok=True)
    fallback_file.write_bytes(sample_bytes)

    missing_rel = (
        "ws/rdp/meus/e8860d43_CONTAGEM_INVENTARIO_B2B.xlsx"
    )
    expected_primary_path = get_local_storage_root() / missing_rel
    assert not expected_primary_path.exists()

    recovered = read_bytes(missing_rel)
    assert recovered == sample_bytes
    assert expected_primary_path.exists()
    assert expected_primary_path.read_bytes() == sample_bytes


@pytest.mark.asyncio
async def test_module_hub_sha256_dedup_multi_origin_tree_and_folder_move_preservation(
    client: AsyncClient,
) -> None:
    """Valida ADR-0008 Fase 1: autodiscovery em /arq/modulos, deduplicação SHA-256 multi-origem (1:1 e Grupos), vínculo automático com Pessoas e preservação ao mover para Compartilhados."""
    from src.core.database import AsyncSessionLocal
    from src.slices.storage.service import get_local_storage_root, ingest_or_link_module_file

    email = f"modhub_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "ModHub Owner"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_slug = f"modhub-{uuid.uuid4().hex[:6]}"
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "ModHub Workspace", "slug": ws_slug},
        headers=headers,
    )
    ws_id = uuid.UUID(ws_resp.json()["id"])

    # 1. Raiz de /arq/modulos lista os módulos instalados mesmo antes de qualquer upload
    exp0 = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module"},
        headers=headers,
    )
    assert exp0.status_code == 200
    bucket_keys = {b["module_key"] for b in exp0.json()["module_buckets"]}
    assert {"conversa", "pessoas", "projects"}.issubset(bucket_keys)

    # 2. Cadastra uma Pessoa com telefone WhatsApp para testar vínculo automático
    person_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Maria Engenheira Campo",
            "person_type": "PF",
            "ct_whatsapp_phone": "(11) 98888-7766",
            "is_customer": True,
        },
        headers=headers,
    )
    assert person_resp.status_code in (200, 201)
    person_id = person_resp.json()["id"]

    # 3. Ingere a MESMA foto (mesmo SHA-256) em 2 conversas 1:1 e 1 grupo
    shared_photo_bytes = _make_png(80, 60, (14, 165, 233))
    async with AsyncSessionLocal() as db:
        f1 = await ingest_or_link_module_file(
            session=db,
            workspace_id=ws_id,
            filename="foto_cto_campo.png",
            content_type="image/png",
            data=shared_photo_bytes,
            module_key="conversa",
            context_group="direct",
            context_id="thread-maria-01",
            context_label="Maria Engenheira Campo",
            target_route="/crm/inbox?thread=thread-maria-01",
            external_ref="wamid-001",
            sender_name="Maria Engenheira Campo",
            caption="Foto do poste CTO-12",
            contact_phone="5511988887766",
            commit=True,
        )
        f2 = await ingest_or_link_module_file(
            session=db,
            workspace_id=ws_id,
            filename="3EB0FORWARDED.png",
            content_type="image/png",
            data=shared_photo_bytes,
            module_key="conversa",
            context_group="direct",
            context_id="thread-carlos-02",
            context_label="Carlos Supervisor",
            target_route="/crm/inbox?thread=thread-carlos-02",
            external_ref="wamid-002",
            sender_name="Carlos Supervisor",
            contact_phone="5521977776655",
            commit=True,
        )
        f3 = await ingest_or_link_module_file(
            session=db,
            workspace_id=ws_id,
            filename="3EB0GROUP.png",
            content_type="image/png",
            data=shared_photo_bytes,
            module_key="conversa",
            context_group="groups",
            context_id="120363999@g.us",
            context_label="Equipe Fibra SP",
            target_route="/crm/grupos?group=grp-01",
            external_ref="wamid-003",
            sender_name="Maria",
            commit=True,
        )

    # Deve ter gerado um único StoredFile (mesmo ID e mesmo ARQ-XXXX) e um único binário principal no disco (layout AAAA/MM)
    assert f1.id == f2.id == f3.id
    ws_root_dir = get_local_storage_root() / "ws" / ws_slug
    non_thumb_files = [p for p in ws_root_dir.rglob("*") if p.is_file() and not p.name.endswith("_thumb.webp")]
    assert len(non_thumb_files) == 1
    assert f1.code and f1.code in non_thumb_files[0].name

    # 4. Árvore de /arq/modulos -> Conversa -> direct (2 contatos) e groups (1 grupo)
    exp_conv = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "conversa"},
        headers=headers,
    )
    assert exp_conv.status_code == 200
    conv_data = exp_conv.json()
    assert len(conv_data["files"]) == 1
    file_item = conv_data["files"][0]
    assert len(file_item["module_links"]) == 3
    assert any(lp["person_id"] == person_id for lp in file_item["linked_persons"])

    conv_bucket = next(b for b in conv_data["module_buckets"] if b["module_key"] == "conversa")
    assert conv_bucket["files_count"] == 1
    grp_by_key = {g["context_group"]: g for g in conv_bucket["groups"]}
    assert len(grp_by_key["direct"]["items"]) == 2
    assert len(grp_by_key["groups"]["items"]) == 1

    # Drill-down em Grupo específico retorna o mesmo arquivo deduplicado
    exp_grp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={
            "scope": "module",
            "module_key": "conversa",
            "context_group": "groups",
            "context_id": "120363999@g.us",
        },
        headers=headers,
    )
    assert exp_grp.status_code == 200
    assert [f["id"] for f in exp_grp.json()["files"]] == [str(f1.id)]

    # 5. Mover para pasta em Compartilhados preserva vínculo com Conversa em /arq/modulos
    sh_folder = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/folders",
        json={"name": "Laudos Aprovados", "scope": "shared"},
        headers=headers,
    )
    folder_id = sh_folder.json()["id"]
    mv_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/batch",
        json={
            "action": "move",
            "file_ids": [str(f1.id)],
            "folder_ids": [],
            "target_folder_id": folder_id,
            "target_scope": "shared",
        },
        headers=headers,
    )
    assert mv_resp.status_code == 200

    # Continua listado tanto na pasta Compartilhados quanto em /arq/modulos -> Conversa
    in_shared = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": folder_id},
        headers=headers,
    )
    assert any(f["id"] == str(f1.id) for f in in_shared.json()["files"])

    still_in_mod = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "conversa"},
        headers=headers,
    )
    assert any(f["id"] == str(f1.id) for f in still_in_mod.json()["files"])


@pytest.mark.asyncio
async def test_personal_scope_isolated_from_module_dedup_and_member_listing(
    client: AsyncClient,
) -> None:
    """Garante que arquivos privados (Meus Arquivos / scope='personal') nunca são sequestrados pela deduplicação SHA-256 de módulos nem listados para outros membros."""
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal
    from src.slices.auth.models import User
    from src.slices.storage.service import ingest_or_link_module_file
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    owner_email = f"priv_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    member_email = f"priv_member_{uuid.uuid4().hex[:6]}@softforge.com"
    for em, nm in ((owner_email, "Owner"), (member_email, "Member")):
        await client.post(
            "/api/v1/auth/register",
            json={"email": em, "password": "Password123!", "full_name": nm},
        )

    owner_tok = (
        await client.post("/api/v1/auth/login", json={"email": owner_email, "password": "Password123!"})
    ).json()["access_token"]
    member_tok = (
        await client.post("/api/v1/auth/login", json={"email": member_email, "password": "Password123!"})
    ).json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}
    member_headers = {"Authorization": f"Bearer {member_tok}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Privacy Org", "slug": f"priv-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    ws_id = uuid.UUID(ws_resp.json()["id"])

    # Adiciona segundo usuário como MEMBER no workspace
    async with AsyncSessionLocal() as session:
        member_uid = (
            await session.execute(select(User.id).where(User.email == member_email))
        ).scalar_one()
        session.add(
            WorkspaceMember(
                workspace_id=ws_id,
                user_id=member_uid,
                role=WorkspaceRole.MEMBER,
            )
        )
        await session.commit()

    # Owner sobe arquivo privado em Meus Arquivos
    secret_bytes = b"CONTRATO_PESSOAL_CONFIDENCIAL_SHA256_TEST"
    up_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        files={"file": ("meu_holerite.pdf", secret_bytes, "application/pdf")},
        data={"scope": "personal"},
        headers=owner_headers,
    )
    assert up_priv.status_code == 201
    priv_id = up_priv.json()["id"]

    # Member lista /storage/files -> NÃO pode enxergar o arquivo pessoal do Owner
    list_member = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/files",
        headers=member_headers,
    )
    assert list_member.status_code == 200
    assert all(f["id"] != priv_id for f in list_member.json()["items"])

    # Se os mesmos bytes entrarem via módulo (ex.: Conversa), cria um NOVO StoredFile scope='module' (sem reusar o personal)
    async with AsyncSessionLocal() as session:
        mod_file = await ingest_or_link_module_file(
            session=session,
            workspace_id=ws_id,
            filename="holerite_recebido_chat.pdf",
            content_type="application/pdf",
            data=secret_bytes,
            module_key="conversa",
            context_group="direct",
            context_id="thread_xyz",
            context_label="Cliente Chat",
            commit=True,
        )

    assert str(mod_file.id) != priv_id
    assert mod_file.scope == "module"

    # Member consegue baixar o anexo de módulo, mas toma 403 no arquivo pessoal original do Owner
    dl_mod = await client.get(f"/api/v1/storage/files/{mod_file.id}/download", headers=member_headers)
    assert dl_mod.status_code == 200
    dl_priv = await client.get(f"/api/v1/storage/files/{priv_id}/download", headers=member_headers)
    assert dl_priv.status_code == 403


@pytest.mark.asyncio
async def test_quick_share_file_and_text_and_short_s_route(client: AsyncClient) -> None:
    """Valida quick-share (imagem e Markdown/texto), pasta Envios Rápidos, /s/{token}, /raw e proteção por senha."""
    email = f"qs_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "QuickShare User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "QuickShare WS", "slug": f"qs-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    # 1. Envio rápido de imagem PNG vinda do clipboard ("image.png") -> captura_*.png + /s/<token> inline
    png_bytes = _make_png(4, 4, (16, 185, 129))
    qs_file = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/quick-share/file",
        files={"file": ("image.png", png_bytes, "image/png")},
        data={"title": "Print do erro"},
        headers=headers,
    )
    assert qs_file.status_code == 201
    qf_data = qs_file.json()
    assert qf_data["folder_name"] == "Envios Rápidos"
    assert qf_data["file"]["scope"] == "shared"
    assert qf_data["file"]["filename"].startswith("captura_")
    assert qf_data["file"]["filename"].endswith(".png")
    img_token = qf_data["share"]["token"]
    assert len(img_token) == 6
    assert qf_data["share"]["share_url"].endswith(f"/s/{img_token}")

    # Rota pública /s/{token} serve a imagem diretamente inline (suportando preview WhatsApp / <img src>)
    pub_img = await client.get(f"/s/{img_token}")
    assert pub_img.status_code == 200
    assert pub_img.headers["content-type"] == "image/png"
    assert "inline;" in pub_img.headers["content-disposition"]
    assert pub_img.content == png_bytes

    # 2. Envio rápido de Markdown com tag <script> -> reaproveita a mesma pasta Envios Rápidos + leitor HTML seguro + /raw
    md_payload = "# Relatório Técnico\n\nTexto com <script>alert(1)</script> e `codigo`."
    qs_text = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/quick-share/text",
        json={"content": md_payload, "format": "md", "title": "Nota de Teste"},
        headers=headers,
    )
    assert qs_text.status_code == 201
    qt_data = qs_text.json()
    assert qt_data["folder_id"] == qf_data["folder_id"]
    assert qt_data["file"]["filename"].endswith(".md")
    md_token = qt_data["share"]["token"]

    pub_md = await client.get(f"/s/{md_token}")
    assert pub_md.status_code == 200
    assert "text/html" in pub_md.headers["content-type"]
    assert "<h1>Relatório Técnico</h1>" in pub_md.text
    assert "<script>alert(1)</script>" not in pub_md.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in pub_md.text
    assert "Copiar Texto" in pub_md.text
    assert "::-webkit-scrollbar-thumb" in pub_md.text
    assert "--scrollbar-thumb" in pub_md.text
    assert "softforge_color_mode_v1" in pub_md.text

    pub_raw = await client.get(f"/s/{md_token}/raw")
    assert pub_raw.status_code == 200
    assert "text/plain" in pub_raw.headers["content-type"]
    assert pub_raw.text == md_payload

    # 3. Envio protegido por senha em /s/{token} -> GET pede senha (200 HTML form) e POST com senha entrega o texto
    qs_locked = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/quick-share/text",
        json={"content": "Conteúdo secreto", "format": "txt", "password": "chave123"},
        headers=headers,
    )
    assert qs_locked.status_code == 201
    locked_token = qs_locked.json()["share"]["token"]

    locked_get = await client.get(f"/s/{locked_token}")
    assert locked_get.status_code == 200
    assert "Acesso protegido por senha" in locked_get.text
    assert "Conteúdo secreto" not in locked_get.text

    locked_wrong = await client.post(f"/s/{locked_token}", data={"password": "errada"})
    assert locked_wrong.status_code == 401
    assert "Senha incorreta" in locked_wrong.text

    locked_ok = await client.post(f"/s/{locked_token}", data={"password": "chave123"})
    assert locked_ok.status_code == 200
    assert "Conteúdo secreto" in locked_ok.text

    # 4. PATCH /shares/{share_id} atualiza senha e validade de um link existente SEM mudar token nem share_url
    img_share_id = qf_data["share"]["id"]
    patched_share = await client.patch(
        f"/api/v1/workspaces/{ws_id}/storage/shares/{img_share_id}",
        json={"title": "Print atualizado", "expires_in_hours": 24, "password": "nova-senha"},
        headers=headers,
    )
    assert patched_share.status_code == 200
    ps_data = patched_share.json()
    assert ps_data["token"] == img_token
    assert ps_data["share_url"] == qf_data["share"]["share_url"]
    assert ps_data["has_password"] is True
    assert ps_data["expires_at"] is not None

    # Agora o GET /s/{img_token} exige senha, POST errado dá 401 e POST correto retorna a imagem inline
    img_locked_get = await client.get(f"/s/{img_token}")
    assert img_locked_get.status_code == 200
    assert "Acesso protegido por senha" in img_locked_get.text

    img_locked_bad = await client.post(f"/s/{img_token}", data={"password": "errada"})
    assert img_locked_bad.status_code == 401

    img_locked_ok = await client.post(f"/s/{img_token}", data={"password": "nova-senha"})
    assert img_locked_ok.status_code == 200
    assert img_locked_ok.headers["content-type"] == "image/png"
    assert img_locked_ok.content == png_bytes


@pytest.mark.asyncio
async def test_storage_repo_explorer_uses_configurable_repo_root(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que `settings.REPO_ROOT` escopa o navegador de servidor sem hardcode em `/var/repo`."""
    custom_root = tmp_path / "sandbox_repo"
    monkeypatch.delenv("STORAGE_SERVER_REPO_ROOT", raising=False)
    monkeypatch.setattr(settings, "REPO_ROOT", str(custom_root))

    email = f"repo_cfg_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Repo Config"},
    )
    await db_session.execute(update(User).where(User.email == email).values(is_superuser=True))
    await db_session.commit()
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Repo Config WS", "slug": f"repo-cfg-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    mk_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/repo/folders",
        json={"parent_path": "", "name": "escopo"},
        headers=headers,
    )
    assert mk_resp.status_code == 201
    assert mk_resp.json()["host_path"] == f"{custom_root}/escopo"
    assert (custom_root / "escopo").is_dir()

    exp_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/repo/explorer",
        headers=headers,
    )
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["root_path"] == str(custom_root)
    assert exp_data["stats"]["root_path"] == str(custom_root)
    assert f"({custom_root})" in exp_data["current_name"]


def _make_sample_pdf(pages: int = 2) -> bytes:
    """Gera um PDF multi-página válido em memória usando Pillow."""
    imgs = [
        Image.new("RGB", (320, 440), (240 - idx * 20, 245, 255))
        for idx in range(pages)
    ]
    buf = io.BytesIO()
    imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
    return buf.getvalue()


@pytest.mark.asyncio
async def test_storage_pdf_thumbnail_generation_lazy_and_corrupt_fallback(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Valida geração WebP de PDF, page_count, geração lazy sob demanda e fallback 404 para PDF corrompido."""
    email = f"pdf_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "PDF Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "PDF Workspace", "slug": f"pdf-ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    # 1. Upload de PDF válido com 2 páginas -> gera miniatura WebP + page_count=2
    pdf_bytes = _make_sample_pdf(pages=2)
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        files={"file": ("contrato_locacao.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up_resp.status_code == 201
    up_data = up_resp.json()
    file_id = up_data["id"]
    file_code = up_data["code"]
    assert up_data["metadata_json"].get("page_count") == 2
    assert up_data["thumbnail_url"]
    assert f"/api/v1/storage/files/{file_id}/thumbnail" in up_data["thumbnail_url"]

    thumb_resp = await client.get(up_data["thumbnail_url"], headers=headers)
    assert thumb_resp.status_code == 200
    assert "image/webp" in thumb_resp.headers["content-type"]
    assert thumb_resp.content[:4] == b"RIFF"
    assert b"WEBP" in thumb_resp.content[:16]

    # 2. Simular PDF legado sem thumbnail em cache e sem page_count -> geração lazy no GET /thumbnail
    stored = (
        await db_session.execute(select(StoredFile).where(StoredFile.id == uuid.UUID(file_id)))
    ).scalar_one()
    assert stored.thumbnail_path
    old_thumb_file = resolve_local_storage_file_path(stored.thumbnail_path)
    if old_thumb_file.exists():
        old_thumb_file.unlink()
    stored.thumbnail_path = None
    stored.metadata_json = {}
    db_session.add(stored)
    await db_session.commit()

    lazy_resp = await client.get(f"/api/v1/storage/files/{file_id}/thumbnail", headers=headers)
    assert lazy_resp.status_code == 200
    assert "image/webp" in lazy_resp.headers["content-type"]
    assert lazy_resp.content[:4] == b"RIFF"
    assert b"WEBP" in lazy_resp.content[:16]

    by_code_resp = await client.get(f"/api/v1/workspaces/{ws_id}/storage/by-code/{file_code}", headers=headers)
    assert by_code_resp.status_code == 200
    assert by_code_resp.json()["metadata_json"].get("page_count") == 2

    # 3. Upload de PDF corrompido não quebra upload e /thumbnail retorna 404 (nunca application/pdf)
    corrupt_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        files={"file": ("corrompido.pdf", b"%PDF-1.7\ncorrompido-invalido", "application/pdf")},
        headers=headers,
    )
    assert corrupt_resp.status_code == 201
    corrupt_id = corrupt_resp.json()["id"]
    corrupt_thumb = await client.get(f"/api/v1/storage/files/{corrupt_id}/thumbnail", headers=headers)
    assert corrupt_thumb.status_code == 404


@pytest.mark.asyncio
async def test_storage_folder_slug_generation_rename_and_explorer_lookup(
    client: AsyncClient,
) -> None:
    """Valida geração única de slug, lookup por UUID/slug no explorer e regeneração no rename."""
    email = f"slug_storage_{uuid.uuid4().hex[:6]}@softforge.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Storage Slugger"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Folder Slugs", "slug": f"ws-fslug-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    # 1. Criação com caracteres PT-BR e deduplicação no mesmo escopo vs escopo diferente
    f1_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/folders",
        json={"name": "Contratos & Faturamento 2026", "scope": "shared"},
        headers=headers,
    )
    assert f1_resp.status_code == 201
    f1 = f1_resp.json()
    assert f1["slug"] == "contratos-faturamento-2026"

    f2_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/folders",
        json={"name": "Contratos & Faturamento 2026", "scope": "shared"},
        headers=headers,
    )
    assert f2_resp.status_code == 201
    assert f2_resp.json()["slug"] == "contratos-faturamento-2026-2"

    f3_personal = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/folders",
        json={"name": "Contratos & Faturamento 2026", "scope": "personal"},
        headers=headers,
    )
    assert f3_personal.status_code == 201
    assert f3_personal.json()["slug"] == "contratos-faturamento-2026"

    # 2. Upload dentro da pasta f1 e acesso ao explorer tanto por UUID quanto por slug
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        data={"folder_id": f1["id"], "scope": "shared"},
        files={"file": ("contrato.txt", b"conteudo contrato", "text/plain")},
        headers=headers,
    )
    assert up_resp.status_code == 201

    by_slug = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": f1["slug"]},
        headers=headers,
    )
    assert by_slug.status_code == 200
    exp_slug = by_slug.json()
    assert exp_slug["current_folder"]["id"] == f1["id"]
    assert exp_slug["current_folder"]["slug"] == f1["slug"]
    assert exp_slug["breadcrumbs"][0]["slug"] == f1["slug"]
    assert any(node["slug"] == f1["slug"] for node in exp_slug["folder_tree"])
    assert len(exp_slug["files"]) == 1
    assert exp_slug["files"][0]["filename"] == "contrato.txt"

    by_uuid = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": f1["id"]},
        headers=headers,
    )
    assert by_uuid.status_code == 200
    assert by_uuid.json()["current_folder"]["slug"] == f1["slug"]

    # 3. Renomear pasta regenera slug e invalida o slug antigo
    rename_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/storage/folders/{f1['id']}",
        json={"name": "Acordos Estratégicos"},
        headers=headers,
    )
    assert rename_resp.status_code == 200
    assert rename_resp.json()["slug"] == "acordos-estrategicos"

    old_lookup = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": "contratos-faturamento-2026"},
        headers=headers,
    )
    assert old_lookup.status_code == 404

    new_lookup = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared", "folder_id": "acordos-estrategicos"},
        headers=headers,
    )
    assert new_lookup.status_code == 200
    assert new_lookup.json()["current_folder"]["id"] == f1["id"]


@pytest.mark.asyncio
async def test_storage_file_read_enforces_allowed_modules_conversa_compat_and_suspension(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Valida _authorize_file_read com allowed_modules (compatível com Conversa 2G) e bloqueio de pessoa suspensa."""
    from datetime import date

    from src.slices.pessoas.models import PessoasPerson
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    owner_email = f"st_own_{uuid.uuid4().hex[:6]}@softforge.com"
    agent_email = f"st_conv_{uuid.uuid4().hex[:6]}@softforge.com"
    for em in (owner_email, agent_email):
        await client.post(
            "/api/v1/auth/register",
            json={"email": em, "password": "Password123!", "full_name": em},
        )
    owner_tok = (
        await client.post(
            "/api/v1/auth/login", json={"email": owner_email, "password": "Password123!"}
        )
    ).json()["access_token"]
    agent_tok = (
        await client.post(
            "/api/v1/auth/login", json={"email": agent_email, "password": "Password123!"}
        )
    ).json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}
    agent_headers = {"Authorization": f"Bearer {agent_tok}"}

    ws_id = (
        await client.post(
            "/api/v1/workspaces",
            json={"name": "Storage Mod WS", "slug": f"st-mod-{uuid.uuid4().hex[:6]}"},
            headers=owner_headers,
        )
    ).json()["id"]

    # Owner sobe 1 mídia de conversa (conversa_media) e 1 anexo de finanças (financas)
    up_conv = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        data={"scope": "module", "entity_type": "conversa_media"},
        files={"file": ("audio.txt", b"conteudo-conversa", "text/plain")},
        headers=owner_headers,
    )
    assert up_conv.status_code == 201
    conv_file_id = up_conv.json()["id"]

    up_fin = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        data={"scope": "module", "entity_type": "financas"},
        files={"file": ("dre.txt", b"conteudo-financas", "text/plain")},
        headers=owner_headers,
    )
    assert up_fin.status_code == 201
    fin_file_id = up_fin.json()["id"]

    # Adiciona membro do satélite Conversa 2G com allowed_modules=["conversa"]
    agent_user = (
        await db_session.execute(select(User).where(User.email == agent_email))
    ).scalar_one()
    ws_uuid = uuid.UUID(ws_id)
    db_session.add(
        WorkspaceMember(
            workspace_id=ws_uuid,
            user_id=agent_user.id,
            role=WorkspaceRole.MEMBER,
            allowed_modules=["conversa"],
        )
    )
    await db_session.commit()

    # 1. Pode baixar mídia do módulo autorizado ("conversa_media" -> "conversa")
    ok_conv = await client.get(
        f"/api/v1/storage/files/{conv_file_id}/download",
        headers=agent_headers,
    )
    assert ok_conv.status_code == 200
    assert ok_conv.content == b"conteudo-conversa"

    # 2. NÃO pode baixar arquivo de módulo não autorizado ("financas")
    denied_fin = await client.get(
        f"/api/v1/storage/files/{fin_file_id}/download",
        headers=agent_headers,
    )
    assert denied_fin.status_code == 403

    # 3. Se pessoa for suspensa (status="blocked"), perde acesso até às mídias de conversa
    db_session.add(
        PessoasPerson(
            workspace_id=ws_uuid,
            user_id=agent_user.id,
            code=902,
            name="ATENDENTE SUSPENSO",
            slug=f"atend-susp-{uuid.uuid4().hex[:6]}",
            person_type="PF",
            status="blocked",
            register_date=date.today(),
            is_user=True,
        )
    )
    await db_session.commit()

    denied_susp = await client.get(
        f"/api/v1/storage/files/{conv_file_id}/download",
        headers=agent_headers,
    )
    assert denied_susp.status_code == 403


@pytest.mark.asyncio
async def test_short_share_password_href_is_html_escaped(client: AsyncClient) -> None:
    """YPJ-TYU: Garante que senha especial em /s/{token} não reflete HTML/atributos sem escape."""
    email = f"qs_xss_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "XSS Test User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "XSS Share WS", "slug": f"qs-xss-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    special_pw = 'p&w"<>1'
    qs_locked = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/quick-share/text",
        json={"content": "Texto protegido", "format": "txt", "password": special_pw},
        headers=headers,
    )
    assert qs_locked.status_code == 201
    token = qs_locked.json()["share"]["token"]

    unlocked = await client.post(f"/s/{token}", data={"password": special_pw})
    assert unlocked.status_code == 200
    assert "Texto protegido" in unlocked.text
    assert f'/s/{token}?download=1&amp;password=' in unlocked.text
    assert 'p&w"<>1' not in unlocked.text











