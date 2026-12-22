from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from src.slices.legendarios.etl_migrate import (
    MysqlConfig,
    _fetch_mysql_table,
    build_user_id_map,
    execute_media_copy,
    generate_migration_sql,
    parse_mysql_tsv_output,
    prepare_media_plan,
    rewrite_avatar_url,
    transform_config_row,
    unescape_mysql_tsv_field,
)


def test_mysql_tsv_unescape_and_parse() -> None:
    assert unescape_mysql_tsv_field(r"\N") is None
    assert unescape_mysql_tsv_field(r"Linha 1\nLinha 2\tCol\\Fim") == "Linha 1\nLinha 2\tCol\\Fim"

    tsv = "uuid-1\tJOÃO\\nSILVA\t\\N\t1\n"
    rows = parse_mysql_tsv_output(tsv, ["id", "nome", "obs", "ativo"])
    assert len(rows) == 1
    assert rows[0]["id"] == "uuid-1"
    assert rows[0]["nome"] == "JOÃO\nSILVA"
    assert rows[0]["obs"] is None
    assert rows[0]["ativo"] == "1"


def test_reconcile_users_and_rewrite_avatars(tmp_path: Path) -> None:
    vdm_users: list[dict[str, str | None]] = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "email": "mauricio@redepronta.com",
            "hashed_password": "$2y$10$legacyhashvalue",
            "full_name": "Mauricio",
            "avatar_url": "/storage/avatars/foto1.jpg",
            "is_active": "1",
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        },
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "email": "novo@legendarios.com",
            "hashed_password": "$2y$10$anotherlegacy",
            "full_name": "Novo Membro",
            "avatar_url": "https://lh3.googleusercontent.com/a/avatar-google",
            "is_active": "1",
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        },
    ]
    existing_pg = {
        "mauricio@redepronta.com": ("45b4843a-9761-41fd-b9d5-da970674a0c7", True),
    }

    uid_map, to_upsert = build_user_id_map(vdm_users, existing_pg)
    assert uid_map["11111111-1111-1111-1111-111111111111"] == "45b4843a-9761-41fd-b9d5-da970674a0c7"
    assert len(to_upsert) == 1
    assert to_upsert[0]["email"] == "novo@legendarios.com"

    vdm_media = tmp_path / "vdm_media"
    (vdm_media / "avatars").mkdir(parents=True)
    img_bytes = b"fake-jpeg-bytes"
    (vdm_media / "avatars" / "foto1.jpg").write_bytes(img_bytes)
    sf_uploads = tmp_path / "sf_uploads"

    stored_rows: list[dict[str, str | None]] = [
        {
            "id": "476ea1dd-7ccc-5067-b179-f9f9a9c14e92",
            "workspace_id": "4072af53-1132-592f-9e05-ce92c2fd9758",
            "uploaded_by_user_id": "22222222-2222-2222-2222-222222222222",
            "scope": "shared",
            "code": "ARQ-0001",
            "title": "Avatar Teste",
            "filename": "foto1.jpg",
            "content_type": "image/jpeg",
            "file_size_bytes": "0",
            "storage_path": "avatars/foto1.jpg",
            "is_public": "1",
            "entity_type": "person",
            "entity_id": "33333333-3333-3333-3333-333333333333",
            "category": "avatar",
            "description": "Avatar Teste",
            "tags": '["avatar"]',
            "metadata_json": '{"title":"Avatar Teste"}',
            "checksum_sha256": hashlib.sha256(img_bytes).hexdigest(),
            "width": "100",
            "height": "100",
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        }
    ]

    items, av_map, meta_map = prepare_media_plan(stored_rows, vdm_media, sf_uploads, "valedasmesas")
    assert len(items) == 1
    assert items[0].file_size_bytes == len(img_bytes)
    rewritten = rewrite_avatar_url("/storage/avatars/foto1.jpg", av_map)
    assert rewritten is not None
    assert rewritten.startswith(
        "/api/v1/storage/files/476ea1dd-7ccc-5067-b179-f9f9a9c14e92/download"
    )
    assert (
        rewrite_avatar_url("https://lh3.googleusercontent.com/a/avatar-google", av_map)
        == "https://lh3.googleusercontent.com/a/avatar-google"
    )

    copied1, already1, missing1 = execute_media_copy(items, dry_run=False)
    assert (copied1, already1, missing1) == (1, 0, 0)
    assert (sf_uploads / "ws" / "valedasmesas" / "legacy" / "avatars" / "foto1.jpg").read_bytes() == img_bytes

    # Segunda execução é 100% idempotente
    copied2, already2, missing2 = execute_media_copy(items, dry_run=False)
    assert (copied2, already2, missing2) == (0, 1, 0)


def test_transform_config_and_generate_idempotent_sql() -> None:
    chave, val = transform_config_row(
        {
            "id": "1088e310-f35a-5f48-a834-6d969572953c",
            "workspace_id": "4072af53-1132-592f-9e05-ce92c2fd9758",
            "chave": "dashboard_modulos",
            "valor": '{"legendarios":true,"missoes":false}',
        }
    )
    assert chave == "dashboard_modules"
    assert val["legendarios"] is True
    assert val["patches"] is True
    assert val["servos"] is True
    assert val["missoes"] is False

    empty_data: dict[str, list[dict[str, str | None]]] = {
        k: []
        for k in (
            "users",
            "oauth_accounts",
            "workspaces",
            "workspace_members",
            "cidades",
            "stored_files",
            "pessoas_persons",
            "legendarios_igrejas",
            "legendarios_eventos",
            "legendarios_profiles",
            "legendarios_eventos_pessoas",
            "legendarios_presencas",
            "legendarios_presencas_pessoas",
            "legendarios_setores",
            "legendarios_servos",
            "legendarios_patches",
            "legendarios_patches_pessoas",
            "legendarios_formularios",
            "legendarios_formularios_respostas",
            "legendarios_missoes",
            "legendarios_missoes_pessoas",
            "legendarios_configuracoes",
        )
    }
    empty_data["workspaces"] = [
        {
            "id": "4072af53-1132-592f-9e05-ce92c2fd9758",
            "name": "Vale das Mesas",
            "slug": "valedasmesas",
            "owner_id": "11111111-1111-1111-1111-111111111111",
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        }
    ]
    empty_data["workspace_members"] = [
        {
            "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "workspace_id": "4072af53-1132-592f-9e05-ce92c2fd9758",
            "user_id": "22222222-2222-2222-2222-222222222222",
            "role": "member",
            "custom_role_key": "legendario",
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        }
    ]
    empty_data["legendarios_presencas"] = [
        {
            "id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "workspace_id": "4072af53-1132-592f-9e05-ce92c2fd9758",
            "legacy_id": "42",
            "evento_id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
            "presenca_pai_id": None,
            "data_referencia": None,
            "expiracao": "120",
            "expiracao_data": None,
            "descricao": "Lista Legada",
            "status": "1",
            "recorrente": "0",
            "recorrencia_dia_semana": None,
            "recorrencia_hora_inicio": None,
            "created_at": "2026-01-01 00:00:00",
            "updated_at": "2026-01-01 00:00:00",
        }
    ]

    sql, _ = generate_migration_sql(
        empty_data,
        {"mauricio@redepronta.com": ("45b4843a-9761-41fd-b9d5-da970674a0c7", True)},
        {},
        {},
    )
    assert "BEGIN;" in sql and "COMMIT;" in sql
    assert "INSERT INTO workspace_members" not in sql
    assert "INSERT INTO workspaces" not in sql
    assert "INSERT INTO pessoas_groups" in sql
    assert "LEGENDÁRIOS" in sql
    assert "INSERT INTO legendarios_bases" in sql
    assert "INSERT INTO workspace_slice_configs" in sql
    assert "'legendarios', TRUE" in sql
    assert "42" in sql
    assert "Lista Legada" in sql


def test_fetch_mysql_table_schema_resilient(monkeypatch) -> None:
    captured_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        captured_cmds.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout="ev-1\tTOP 1\t\\N\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    cfg = MysqlConfig(
        host="127.0.0.1",
        port="3306",
        database="vdm_pro_db",
        username="u",
        password="p",
    )
    schema = {"legendarios_eventos": {"id", "nome"}}

    assert _fetch_mysql_table(cfg, "legendarios_patches", ["id", "nome"], schema=schema) == []
    assert captured_cmds == []

    rows = _fetch_mysql_table(
        cfg,
        "legendarios_eventos",
        ["id", "nome", "patch_servico_imagem_id"],
        schema=schema,
    )
    assert len(rows) == 1
    assert rows[0] == {"id": "ev-1", "nome": "TOP 1", "patch_servico_imagem_id": None}
    assert "SELECT id, nome, NULL AS patch_servico_imagem_id FROM legendarios_eventos;" in captured_cmds[0][-1]
