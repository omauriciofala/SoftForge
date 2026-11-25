"""Testes automatizados da fatia modular Docs (Admin CRUD, Revisões, Privacidade, /llms.txt e MCP)."""

from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient, tag: str = "a") -> tuple[str, dict[str, str]]:
    email = f"docs_{tag}_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"Operador {tag.upper()}"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    client.cookies.clear()
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace Docs {tag}", "slug": f"docs-{tag}-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    return ws_res.json()["id"], headers


@pytest.mark.asyncio
async def test_docs_crud_revisions_privacy_llms_and_openapi(client: AsyncClient) -> None:
    """Valida hierarquia BookStack completa, revisões+restore, isolamento public/internal/workspace, /llms.txt e OpenAPI."""
    ws_id, headers = await _setup_workspace(client, "owner")
    _other_ws_id, other_headers = await _setup_workspace(client, "intruder")

    # 1. Criar Estante pública (`softforge`) e Estante privada (`mr-fiber`)
    sh_pub = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/shelves",
        json={
            "slug": "softforge",
            "name": "SoftForge",
            "description": "Documentação oficial da plataforma",
            "visibility": "public",
            "tags": ["softforge", "framework"],
        },
        headers=headers,
    )
    assert sh_pub.status_code == 201
    sh_pub_id = sh_pub.json()["id"]

    sh_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/shelves",
        json={
            "slug": "mr-fiber",
            "name": "Mr. Fiber",
            "description": "Manuais internos operacionais",
            "visibility": "internal",
        },
        headers=headers,
    )
    assert sh_priv.status_code == 201
    sh_priv_id = sh_priv.json()["id"]

    # 2. Criar Livros: Manual do Desenvolvedor (public), Manual Operacional (internal em 2 estantes), Livro Solto (internal)
    bk_dev = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books",
        json={
            "slug": "manual-do-desenvolvedor",
            "name": "Manual do Desenvolvedor",
            "description": "Guias técnicos da API SoftForge e agentes MCP",
            "visibility": "public",
            "is_developer_manual": True,
            "shelf_ids": [sh_pub_id],
        },
        headers=headers,
    )
    assert bk_dev.status_code == 201
    bk_dev_id = bk_dev.json()["id"]

    bk_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books",
        json={
            "slug": "manual-operacional",
            "name": "Manual Operacional",
            "description": "Procedimentos internos",
            "visibility": "internal",
            "shelf_ids": [sh_priv_id, sh_pub_id],
        },
        headers=headers,
    )
    assert bk_priv.status_code == 201
    bk_priv_id = bk_priv.json()["id"]
    assert set(bk_priv.json()["shelf_ids"]) == {sh_priv_id, sh_pub_id}

    bk_loose = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books",
        json={
            "slug": "reunioes",
            "name": "REUNIÕES",
            "description": "Atas soltas sem estante",
            "visibility": "internal",
        },
        headers=headers,
    )
    assert bk_loose.status_code == 201

    # 3. Capítulo + Páginas no Manual do Desenvolvedor
    ch_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_dev_id}/chapters",
        json={"slug": "primeiros-passos", "name": "Primeiros Passos", "sort_order": 1},
        headers=headers,
    )
    assert ch_res.status_code == 201
    ch_id = ch_res.json()["id"]

    pg_loose = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_dev_id}/pages",
        json={
            "slug": "visao-geral",
            "title": "Visão Geral da API",
            "summary": "Introdução pública aos recursos SoftForge",
            "content_md": "## Visão Geral\nTexto introdutório da v1.",
            "visibility": "public",
            "status": "published",
            "sort_order": 0,
        },
        headers=headers,
    )
    assert pg_loose.status_code == 201
    pg_loose_id = pg_loose.json()["id"]

    pg_ch = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_dev_id}/pages",
        json={
            "slug": "inicio-rapido",
            "chapter_id": ch_id,
            "title": "Início Rápido",
            "summary": "Primeiras chamadas autenticadas",
            "content_md": "## Autenticação\nEnvie Bearer token.\n### Exemplo cURL\n```bash\ncurl -H 'Authorization: Bearer ...'\n```",
            "visibility": "public",
            "status": "published",
            "sort_order": 1,
        },
        headers=headers,
    )
    assert pg_ch.status_code == 201
    assert len(pg_ch.json()["headings"]) == 2
    assert pg_ch.json()["prev_page"]["slug"] == "visao-geral"

    # Página draft no livro público + página marcada public dentro de livro internal (nunca pode vazar!)
    pg_draft = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_dev_id}/pages",
        json={
            "slug": "rascunho-secreto",
            "title": "Rascunho Secreto",
            "content_md": "SEGREDO_DRAFT_NAO_VAZAR",
            "visibility": "public",
            "status": "draft",
        },
        headers=headers,
    )
    assert pg_draft.status_code == 201

    pg_priv_in_priv_book = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_priv_id}/pages",
        json={
            "slug": "runbook-noc",
            "title": "Runbook NOC Fibra",
            "content_md": "SENHA_NOC_CONFIDENCIAL",
            "visibility": "internal",
            "status": "published",
        },
        headers=headers,
    )
    assert pg_priv_in_priv_book.status_code == 201

    pg_pub_flag_inside_priv_book = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/books/{bk_priv_id}/pages",
        json={
            "slug": "pagina-marcada-public-em-livro-privado",
            "title": "Interno Disfarçado",
            "content_md": "CONFIDENCIAL_LIVRO_PRIVADO",
            "visibility": "public",
            "status": "published",
        },
        headers=headers,
    )
    assert pg_pub_flag_inside_priv_book.status_code == 201

    # 4. Revisões + Restore
    upd1 = await client.put(
        f"/api/v1/workspaces/{ws_id}/docs/pages/{pg_loose_id}",
        json={"content_md": "## Visão Geral\nTexto atualizado v2.", "change_note": "Ajuste v2"},
        headers=headers,
    )
    assert upd1.status_code == 200
    assert upd1.json()["current_revision_number"] == 2

    upd2 = await client.put(
        f"/api/v1/workspaces/{ws_id}/docs/pages/{pg_loose_id}",
        json={"content_md": "## Visão Geral\nTexto atualizado v3.", "change_note": "Ajuste v3"},
        headers=headers,
    )
    assert upd2.status_code == 200
    assert upd2.json()["current_revision_number"] == 3

    revs_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/docs/pages/{pg_loose_id}/revisions",
        headers=headers,
    )
    assert revs_res.status_code == 200
    revs = revs_res.json()
    assert len(revs) == 3
    v1_id = next(r["id"] for r in revs if r["revision_number"] == 1)

    restore_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/docs/pages/{pg_loose_id}/revisions/{v1_id}/restore",
        headers=headers,
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["restored_from_revision"] == 1
    assert restore_res.json()["page"]["current_revision_number"] == 4
    assert "Texto introdutório da v1." in restore_res.json()["page"]["content_md"]

    # 5. Portal Público — Anônimo vs Membro vs Intruso de outro workspace
    client.cookies.clear()
    anon_boot = await client.get("/api/v1/docs/public/bootstrap")
    assert anon_boot.status_code == 200
    boot_data = anon_boot.json()
    assert boot_data["authenticated"] is False
    assert [s["slug"] for s in boot_data["shelves"]] == ["softforge"]
    assert boot_data["uncategorized_books"] == []
    assert boot_data["developer_book"]["slug"] == "manual-do-desenvolvedor"
    # Na estante pública `softforge`, o livro `manual-operacional` (internal) não deve aparecer
    assert [b["slug"] for b in boot_data["shelves"][0]["books"]] == ["manual-do-desenvolvedor"]

    assert (await client.get("/api/v1/docs/public/shelves/mr-fiber")).status_code == 404
    assert (await client.get("/api/v1/docs/public/books/manual-operacional")).status_code == 404
    assert (await client.get("/api/v1/docs/public/books/manual-do-desenvolvedor/pages/rascunho-secreto")).status_code == 404
    assert (
        await client.get(
            "/api/v1/docs/public/books/manual-operacional/pages/pagina-marcada-public-em-livro-privado"
        )
    ).status_code == 404

    anon_search = await client.get("/api/v1/docs/public/search", params={"q": ""})
    assert anon_search.status_code == 200
    anon_slugs = {item["slug"] for item in anon_search.json()["items"]}
    assert "inicio-rapido" in anon_slugs
    assert "rascunho-secreto" not in anon_slugs
    assert "runbook-noc" not in anon_slugs
    assert "manual-operacional" not in anon_slugs

    # Usuário de outro workspace NÃO vê conteúdo internal deste workspace
    intruder_book = await client.get("/api/v1/docs/public/books/manual-operacional", headers=other_headers)
    assert intruder_book.status_code == 404

    # Membro autenticado do workspace vê estantes e livros internos + uncategorized
    member_boot = await client.get("/api/v1/docs/public/bootstrap", headers=headers)
    assert member_boot.status_code == 200
    assert member_boot.json()["authenticated"] is True
    assert member_boot.json()["can_edit_admin"] is True
    assert {"softforge", "mr-fiber"} <= {s["slug"] for s in member_boot.json()["shelves"]}
    assert "reunioes" in {b["slug"] for b in member_boot.json()["uncategorized_books"]}

    member_priv_pg = await client.get(
        "/api/v1/docs/public/books/manual-operacional/pages/runbook-noc",
        headers=headers,
    )
    assert member_priv_pg.status_code == 200
    assert "SENHA_NOC_CONFIDENCIAL" in member_priv_pg.json()["content_md"]

    # 6. Endpoints /developers, /llms.txt, /llms-full.txt e OpenAPI JSON/YAML
    dev_portal = await client.get("/api/v1/docs/public/developers")
    assert dev_portal.status_code == 200
    dev_tree = dev_portal.json()["book"]
    assert dev_tree["slug"] == "manual-do-desenvolvedor"
    assert [p["slug"] for p in dev_tree["loose_pages"]] == ["visao-geral"]
    assert [c["slug"] for c in dev_tree["chapters"]] == ["primeiros-passos"]

    llms = await client.get("/llms.txt")
    assert llms.status_code == 200
    assert "Início Rápido" in llms.text
    assert "Runbook NOC Fibra" not in llms.text
    assert "Rascunho Secreto" not in llms.text

    llms_full = await client.get("/llms-full.txt")
    assert llms_full.status_code == 200
    assert "Texto introdutório da v1." in llms_full.text
    assert "SENHA_NOC_CONFIDENCIAL" not in llms_full.text
    assert "SEGREDO_DRAFT_NAO_VAZAR" not in llms_full.text
    assert "CONFIDENCIAL_LIVRO_PRIVADO" not in llms_full.text

    oas_json = await client.get("/developers/openapi.json")
    assert oas_json.status_code == 200
    assert str(oas_json.json().get("openapi", "")).startswith("3.")
    assert "paths" in oas_json.json()

    oas_yaml = await client.get("/developers/openapi.yaml")
    assert oas_yaml.status_code == 200
    assert "openapi:" in oas_yaml.text
    assert "paths:" in oas_yaml.text


@pytest.mark.asyncio
async def test_docs_mcp_tools_end_to_end(client: AsyncClient) -> None:
    """Valida todas as ferramentas MCP nativas da fatia docs via barramento /api/v1/mcp/tools/execute."""
    ws_id, headers = await _setup_workspace(client, "mcp")

    async def _call(tool_name: str, arguments: dict[str, object]) -> dict[str, object]:
        res = await client.post(
            f"/api/v1/workspaces/{ws_id}/mcp/execute",
            json={"tool_name": tool_name, "arguments": arguments},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["is_error"] is False, body
        return json.loads(body["content"][0]["text"])

    sh = await _call(
        "upsert_docs_shelf",
        {"slug": "softforge", "name": "SoftForge", "visibility": "public"},
    )
    assert sh["action"] == "created"

    bk = await _call(
        "upsert_docs_book",
        {
            "slug": "guia-mcp",
            "name": "Guia MCP",
            "visibility": "public",
            "shelf_slugs": ["softforge"],
        },
    )
    assert bk["action"] == "created"

    ch = await _call(
        "upsert_docs_chapter",
        {"book_slug": "guia-mcp", "slug": "intro", "name": "Introdução", "sort_order": 1},
    )
    assert ch["action"] == "created"

    pg = await _call(
        "upsert_docs_page",
        {
            "book_slug": "guia-mcp",
            "chapter_slug": "intro",
            "slug": "ola-mcp",
            "title": "Olá MCP",
            "content_md": "## Olá\nDocumento criado via MCP.",
            "visibility": "public",
            "status": "published",
        },
    )
    assert pg["action"] == "created"

    shelves = await _call("list_docs_shelves", {})
    assert isinstance(shelves, list)
    assert len(shelves) == 1

    book_tree = await _call("get_docs_book", {"book_slug": "guia-mcp"})
    assert book_tree["slug"] == "guia-mcp"

    page_doc = await _call("get_docs_page", {"book_slug": "guia-mcp", "page_slug": "ola-mcp"})
    assert "Documento criado via MCP." in str(page_doc["content_md"])

    search_res = await _call("search_docs", {"query": "MCP"})
    assert search_res["total"] >= 1

    deleted = await _call("delete_docs_page", {"book_slug": "guia-mcp", "page_slug": "ola-mcp"})
    assert deleted["deleted"] is True
