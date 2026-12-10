import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from src.config import settings
from src.core.database import AsyncSessionLocal
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import (
    StorageFileModuleLink,
    StorageFilePersonLink,
    StorageFolder,
    StoredFile,
)
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole


@pytest.fixture(autouse=True)
def _isolate_storage_local_dir(
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Isola STORAGE_LOCAL_DIR em tmp_path durante a execução da suíte."""
    isolated = tmp_path / "isolated_perf_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))


async def _register_and_login(
    client: AsyncClient,
    email_prefix: str,
    full_name: str,
) -> tuple[dict[str, str], str]:
    email = f"{email_prefix}_{uuid.uuid4().hex[:8]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, email


async def _setup_workspace_with_owner(
    client: AsyncClient,
    prefix: str = "perf",
) -> tuple[uuid.UUID, uuid.UUID, dict[str, str]]:
    headers, email = await _register_and_login(client, prefix, "Explorer Owner")
    ws_slug = f"{prefix}-ws-{uuid.uuid4().hex[:6]}"
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace {ws_slug}", "slug": ws_slug},
        headers=headers,
    )
    assert ws_resp.status_code in (200, 201)
    ws_id = uuid.UUID(ws_resp.json()["id"])

    async with AsyncSessionLocal() as db:
        owner_id = await db.scalar(select(User.id).where(User.email == email))
        assert owner_id is not None

    return ws_id, owner_id, headers


async def _add_member(
    client: AsyncClient,
    ws_id: uuid.UUID,
    prefix: str = "member",
) -> tuple[uuid.UUID, dict[str, str]]:
    headers, email = await _register_and_login(client, prefix, "Explorer Member")
    async with AsyncSessionLocal() as db:
        member_id = await db.scalar(select(User.id).where(User.email == email))
        assert member_id is not None
        db.add(
            WorkspaceMember(
                workspace_id=ws_id,
                user_id=member_id,
                role=WorkspaceRole.MEMBER,
            )
        )
        await db.commit()
    return member_id, headers


def _make_raw_stored_file(
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    file_size_bytes: int,
    scope: str | None = "shared",
    folder_id: uuid.UUID | None = None,
    content_type: str = "application/octet-stream",
    is_trashed: bool = False,
    code: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    tags: list[str] | None = None,
    created_at: datetime | None = None,
) -> StoredFile:
    fid = uuid.uuid4()
    ts = created_at or datetime.now(UTC)
    digest = hashlib.sha256(f"{fid}-{filename}".encode()).hexdigest()
    return StoredFile(
        id=fid,
        workspace_id=workspace_id,
        uploaded_by_user_id=user_id,
        folder_id=folder_id,
        scope=scope,
        code=code if code is not None else f"ARQ-{fid.hex[:4].upper()}",
        filename=filename,
        content_type=content_type,
        file_size_bytes=file_size_bytes,
        storage_path=f"ws/test/{fid.hex[:8]}_{filename}",
        checksum_sha256=digest,
        is_trashed=is_trashed,
        entity_type=entity_type,
        entity_id=entity_id,
        tags=tags if tags is not None else [],
        created_at=ts,
        updated_at=ts,
    )


@pytest.mark.asyncio
async def test_explorer_sql_stats_folder_counts_and_privacy_parity(
    client: AsyncClient,
) -> None:
    """Valida paridade de stats globais, contadores de pastas e isolamento de arquivos pessoais sem dupla contagem."""
    ws_id, owner_id, owner_headers = await _setup_workspace_with_owner(client, "stats")
    member_id, member_headers = await _add_member(client, ws_id, "stats_m")

    async with AsyncSessionLocal() as db:
        folder = StorageFolder(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            scope="shared",
            owner_user_id=owner_id,
            name="Contratos",
            slug="contratos",
            acl_rules={},
        )
        db.add(folder)
        await db.flush()

        # 1. Personal do Owner (100 bytes) e Personal do Member (200 bytes - invisível ao Owner)
        f_owner_pers = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="meu_doc.txt",
            file_size_bytes=100,
            scope="personal",
        )
        f_member_pers = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=member_id,
            filename="segredo_member.txt",
            file_size_bytes=200,
            scope="personal",
        )
        # 2. Shared na pasta Contratos (150 bytes) e Shared na raiz (250 bytes)
        f_shared_folder = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="contrato_a.pdf",
            file_size_bytes=150,
            scope="shared",
            folder_id=folder.id,
        )
        f_shared_root = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="planilha_raiz.csv",
            file_size_bytes=250,
            scope="shared",
        )
        # 3. Lixeira do Owner (50 bytes) e Lixeira pessoal do Member (90 bytes - invisível ao Owner)
        f_trash_owner = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="descartado.log",
            file_size_bytes=50,
            scope="shared",
            is_trashed=True,
        )
        f_trash_member_pers = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=member_id,
            filename="lixo_privado_membro.log",
            file_size_bytes=90,
            scope="personal",
            is_trashed=True,
        )
        # 4. Arquivo de módulo movido para pasta shared mantendo module_links (400 bytes)
        f_moved_mod = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="laudo_movido.pdf",
            file_size_bytes=400,
            scope="shared",
            folder_id=folder.id,
        )
        db.add_all(
            [
                f_owner_pers,
                f_member_pers,
                f_shared_folder,
                f_shared_root,
                f_trash_owner,
                f_trash_member_pers,
                f_moved_mod,
            ]
        )
        await db.flush()
        db.add(
            StorageFileModuleLink(
                workspace_id=ws_id,
                file_id=f_moved_mod.id,
                module_key="conversa",
                context_group="direct",
                context_id="thread-moved",
                context_label="Contato Movido",
            )
        )
        await db.commit()

        # 5. Arquivo de módulo com 2 links no mesmo workspace (300 bytes -> não pode dobrar)
        mod_bytes = b"M" * 300
        await ingest_or_link_module_file(
            session=db,
            workspace_id=ws_id,
            filename="anexo_duplo.bin",
            content_type="application/octet-stream",
            data=mod_bytes,
            module_key="conversa",
            context_group="direct",
            context_id="thread-1",
            context_label="Chat 1",
            external_ref="ref-1",
            commit=True,
        )
        await ingest_or_link_module_file(
            session=db,
            workspace_id=ws_id,
            filename="anexo_duplo.bin",
            content_type="application/octet-stream",
            data=mod_bytes,
            module_key="conversa",
            context_group="groups",
            context_id="grp-1",
            context_label="Grupo 1",
            external_ref="ref-2",
            commit=True,
        )

    resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "shared"},
        headers=owner_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    stats = data["stats"]

    assert stats["personal_files_count"] == 1
    assert stats["personal_bytes"] == 100
    assert stats["shared_files_count"] == 3  # 150 + 250 + 400
    assert stats["shared_bytes"] == 800
    assert stats["module_files_count"] == 2  # f_moved_mod (400) + anexo_duplo (300), sem duplicar links
    assert stats["module_bytes"] == 700
    assert stats["trash_files_count"] == 1
    assert stats["trash_bytes"] == 50
    assert stats["total_files"] == 5  # 1 personal + 3 shared + 1 module-only

    # Na raiz de shared: apenas planilha_raiz (laudo_movido está dentro da pasta Contratos)
    assert [f["filename"] for f in data["files"]] == ["planilha_raiz.csv"]
    assert len(data["folders"]) == 1
    assert data["folders"][0]["files_count"] == 2
    assert data["folders"][0]["total_bytes"] == 550

    # Visão do membro confirma seus próprios stats pessoais e não enxerga arquivo pessoal do owner
    m_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "personal"},
        headers=member_headers,
    )
    assert m_resp.status_code == 200
    m_data = m_resp.json()
    assert [f["filename"] for f in m_data["files"]] == ["segredo_member.txt"]
    assert m_data["stats"]["personal_files_count"] == 1
    assert m_data["stats"]["personal_bytes"] == 200


@pytest.mark.asyncio
async def test_explorer_personal_scope_ignores_many_module_files(
    client: AsyncClient,
) -> None:
    """Garante que /arq/meus (scope=personal) retorna apenas arquivos pessoais mesmo com centenas de anexos de módulos."""
    ws_id, owner_id, headers = await _setup_workspace_with_owner(client, "pers")
    base_ts = datetime.now(UTC) - timedelta(hours=5)

    async with AsyncSessionLocal() as db:
        bulk_files: list[StoredFile] = []
        bulk_links: list[StorageFileModuleLink] = []
        for idx in range(240):
            fi = _make_raw_stored_file(
                workspace_id=ws_id,
                user_id=owner_id,
                filename=f"wpp_media_{idx:03d}.jpg",
                file_size_bytes=1024,
                scope="module",
                content_type="image/jpeg",
                created_at=base_ts + timedelta(seconds=idx),
            )
            bulk_files.append(fi)
            bulk_links.append(
                StorageFileModuleLink(
                    workspace_id=ws_id,
                    file_id=fi.id,
                    module_key="conversa",
                    context_group="direct",
                    context_id="thread-heavy",
                    context_label="Contato Pesado",
                )
            )
        db.add_all(bulk_files)
        await db.flush()
        db.add_all(bulk_links)

        for idx in range(2):
            db.add(
                _make_raw_stored_file(
                    workspace_id=ws_id,
                    user_id=owner_id,
                    filename=f"pessoal_{idx}.txt",
                    file_size_bytes=512,
                    scope="personal",
                    content_type="text/plain",
                    created_at=base_ts + timedelta(minutes=idx),
                )
            )
        await db.commit()

    resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "personal"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert sorted(f["filename"] for f in data["files"]) == ["pessoal_0.txt", "pessoal_1.txt"]
    assert data["module_buckets"] == []
    assert data["stats"]["personal_files_count"] == 2
    assert data["stats"]["module_files_count"] == 240


@pytest.mark.asyncio
async def test_explorer_caps_200_and_500_across_scopes(
    client: AsyncClient,
) -> None:
    """Valida teto seguro de 200 arquivos em home/all/module raiz e até 500 em contextos/pastas/buscas."""
    ws_id, owner_id, headers = await _setup_workspace_with_owner(client, "caps")
    base_ts = datetime.now(UTC) - timedelta(hours=6)

    async with AsyncSessionLocal() as db:
        files: list[StoredFile] = []
        links: list[StorageFileModuleLink] = []
        for idx in range(250):
            fi = _make_raw_stored_file(
                workspace_id=ws_id,
                user_id=owner_id,
                filename=f"bulk_item_{idx:03d}.pdf",
                file_size_bytes=200,
                scope="module",
                content_type="application/pdf",
                created_at=base_ts + timedelta(seconds=idx),
            )
            files.append(fi)
            links.append(
                StorageFileModuleLink(
                    workspace_id=ws_id,
                    file_id=fi.id,
                    module_key="conversa",
                    context_group="direct",
                    context_id="thread-big",
                    context_label="Thread Grande",
                )
            )
        db.add_all(files)
        await db.flush()
        db.add_all(links)
        await db.commit()

    home_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "home"},
        headers=headers,
    )
    assert home_resp.status_code == 200
    assert len(home_resp.json()["files"]) == 200

    all_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "all"},
        headers=headers,
    )
    assert all_resp.status_code == 200
    assert len(all_resp.json()["files"]) == 200

    mod_root_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "conversa"},
        headers=headers,
    )
    assert mod_root_resp.status_code == 200
    assert len(mod_root_resp.json()["files"]) == 200

    mod_ctx_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={
            "scope": "module",
            "module_key": "conversa",
            "context_group": "direct",
            "context_id": "thread-big",
        },
        headers=headers,
    )
    assert mod_ctx_resp.status_code == 200
    assert len(mod_ctx_resp.json()["files"]) == 250

    search_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "home", "search": "bulk_item_"},
        headers=headers,
    )
    assert search_resp.status_code == 200
    assert len(search_resp.json()["files"]) == 250


@pytest.mark.asyncio
async def test_explorer_sql_filters_search_media_person_and_folder_acl(
    client: AsyncClient,
) -> None:
    """Valida busca SQL (nome, código legado, tags, pessoa, contexto módulo), media_group, person_id e ACL de pastas."""
    ws_id, owner_id, owner_headers = await _setup_workspace_with_owner(client, "filt")
    _member_id, member_headers = await _add_member(client, ws_id, "filt_m")

    async with AsyncSessionLocal() as db:
        person = PessoasPerson(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            name="JOAO TESTE SQL",
            slug=f"joao-sql-{uuid.uuid4().hex[:6]}",
            code=10,
        )
        db.add(person)
        await db.flush()

        # Pasta restrita negando visualização para MEMBER via acl_rules
        restricted_folder = StorageFolder(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            scope="shared",
            owner_user_id=owner_id,
            name="Diretoria Restrita",
            slug="diretoria-restrita",
            acl_rules={
                "roles": {
                    "member": {
                        "view": False,
                        "upload": False,
                        "edit": False,
                        "delete": False,
                        "share": False,
                    }
                },
                "users": {},
            },
        )
        db.add(restricted_folder)
        await db.flush()

        f_secret = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="segredo_diretoria.txt",
            file_size_bytes=120,
            scope="shared",
            folder_id=restricted_folder.id,
            content_type="text/plain",
        )
        # Registro legado sem code salvo em coluna (ARQ-<hex4(id)>) vinculado à Pessoa e tag
        legacy_id = uuid.UUID("7f3a0000-0000-4000-8000-000000000001")
        f_person_legacy = StoredFile(
            id=legacy_id,
            workspace_id=ws_id,
            uploaded_by_user_id=owner_id,
            scope="shared",
            code=None,
            filename="contrato_assinado.pdf",
            content_type="application/pdf",
            file_size_bytes=500,
            storage_path="ws/test/legacy_contrato.pdf",
            checksum_sha256=hashlib.sha256(b"legacy-doc").hexdigest(),
            tags=["fibra-2026", "vip"],
        )
        f_img = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="foto_campo.png",
            file_size_bytes=300,
            scope="module",
            content_type="image/png",
        )
        f_audio = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="voz.ogg",
            file_size_bytes=200,
            scope="shared",
            content_type="audio/ogg",
        )
        f_video = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="drone.mp4",
            file_size_bytes=900,
            scope="shared",
            content_type="video/mp4",
        )
        db.add_all([f_secret, f_person_legacy, f_img, f_audio, f_video])
        await db.flush()

        db.add(
            StorageFilePersonLink(
                workspace_id=ws_id,
                file_id=f_person_legacy.id,
                person_id=person.id,
                role_label="Titular",
            )
        )
        db.add(
            StorageFileModuleLink(
                workspace_id=ws_id,
                file_id=f_img.id,
                module_key="conversa",
                context_group="groups",
                context_id="grp-norte",
                context_label="Operacoes Norte",
                caption="Foto do armario CTO",
            )
        )
        await db.commit()
        person_id = str(person.id)

    # 1. Membro sem permissão na pasta restrita não vê segredo_diretoria em home/all/shared
    for sc in ("home", "all", "shared"):
        m_res = await client.get(
            f"/api/v1/workspaces/{ws_id}/storage/explorer",
            params={"scope": sc, "search": "segredo_diretoria"},
            headers=member_headers,
        )
        assert m_res.status_code == 200
        assert m_res.json()["files"] == []

    # 2. Owner vê o arquivo restrito em home
    o_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "home", "search": "segredo_diretoria"},
        headers=owner_headers,
    )
    assert [f["filename"] for f in o_res.json()["files"]] == ["segredo_diretoria.txt"]

    # 3. Buscas SQL por código legado ARQ-7F3A, tag, nome da Pessoa vinculada e caption/context_label do módulo
    for q, expected in (
        ("ARQ-7F3A", ["contrato_assinado.pdf"]),
        ("fibra-2026", ["contrato_assinado.pdf"]),
        ("JOAO TESTE SQL", ["contrato_assinado.pdf"]),
        ("Operacoes Norte", ["foto_campo.png"]),
        ("armario CTO", ["foto_campo.png"]),
    ):
        s_res = await client.get(
            f"/api/v1/workspaces/{ws_id}/storage/explorer",
            params={"scope": "home", "search": q},
            headers=owner_headers,
        )
        assert s_res.status_code == 200
        assert [f["filename"] for f in s_res.json()["files"]] == expected, f"Falha na busca '{q}'"

    # 4. Filtros SQL por media_group e person_id
    for mg, expected in (
        ("image", ["foto_campo.png"]),
        ("audio", ["voz.ogg"]),
        ("video", ["drone.mp4"]),
    ):
        mg_res = await client.get(
            f"/api/v1/workspaces/{ws_id}/storage/explorer",
            params={"scope": "home", "media_group": mg},
            headers=owner_headers,
        )
        assert [f["filename"] for f in mg_res.json()["files"]] == expected

    doc_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "home", "media_group": "document"},
        headers=owner_headers,
    )
    assert sorted(f["filename"] for f in doc_res.json()["files"]) == [
        "contrato_assinado.pdf",
        "segredo_diretoria.txt",
    ]

    pers_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "all", "person_id": person_id},
        headers=owner_headers,
    )
    assert [f["filename"] for f in pers_res.json()["files"]] == ["contrato_assinado.pdf"]


@pytest.mark.asyncio
async def test_explorer_module_buckets_sql_dedup_and_legacy_fallback(
    client: AsyncClient,
) -> None:
    """Valida agregação SQL de module_buckets sem dupla contagem e com suporte a anexos legados sem StorageFileModuleLink."""
    ws_id, owner_id, headers = await _setup_workspace_with_owner(client, "modleg")

    async with AsyncSessionLocal() as db:
        f_dedup = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="comprovante_chat.png",
            file_size_bytes=750,
            scope="module",
            content_type="image/png",
        )
        # Registro legado apenas com entity_type/entity_id sem StorageFileModuleLink
        f_legacy_ticket = _make_raw_stored_file(
            workspace_id=ws_id,
            user_id=owner_id,
            filename="evidencia_chamado.txt",
            file_size_bytes=320,
            scope="module",
            content_type="text/plain",
            entity_type="tickets",
            entity_id="tkt-999",
        )
        db.add_all([f_dedup, f_legacy_ticket])
        await db.flush()
        db.add_all(
            [
                StorageFileModuleLink(
                    workspace_id=ws_id,
                    file_id=f_dedup.id,
                    module_key="conversa",
                    context_group="direct",
                    context_id="c-1",
                    context_label="Contato 1",
                ),
                StorageFileModuleLink(
                    workspace_id=ws_id,
                    file_id=f_dedup.id,
                    module_key="conversa",
                    context_group="direct",
                    context_id="c-2",
                    context_label="Contato 2",
                ),
            ]
        )
        await db.commit()

    for sc in ("module", "home"):
        resp = await client.get(
            f"/api/v1/workspaces/{ws_id}/storage/explorer",
            params={"scope": sc},
            headers=headers,
        )
        assert resp.status_code == 200
        buckets = {b["module_key"]: b for b in resp.json()["module_buckets"]}

        # Conversa tem 2 contextos diretos apontando para o mesmo arquivo -> 1 arquivo / 750 bytes no módulo e no grupo
        conv = buckets["conversa"]
        assert conv["files_count"] == 1
        assert conv["total_bytes"] == 750
        assert len(conv["groups"]) == 1
        assert conv["groups"][0]["files_count"] == 1
        assert conv["groups"][0]["total_bytes"] == 750
        assert len(conv["groups"][0]["items"]) == 2

        # Ticket legado sem module_link é computado no fallback SQL leve
        tkt = buckets["tickets"]
        assert tkt["files_count"] == 1
        assert tkt["total_bytes"] == 320

    # Drill-down por module_key + context_id no registro legado retorna o arquivo normalmente
    tkt_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "tickets", "context_id": "tkt-999"},
        headers=headers,
    )
    assert tkt_resp.status_code == 200
    assert [f["filename"] for f in tkt_resp.json()["files"]] == ["evidencia_chamado.txt"]
