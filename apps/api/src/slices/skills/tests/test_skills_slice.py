"""Testes automatizados da fatia Skills Hub, Vitrine Pública e MCPs Virtuais Streamable HTTP."""

import io
import json
import uuid
import zipfile

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.skills.seed_articles import seed_antigravity_cli_articles


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    email = f"skills_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Operador Skills"},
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
        json={"name": "Workspace Skills Hub", "slug": f"skills-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    return ws_res.json()["id"], headers


def _make_skill_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in files.items():
            zf.writestr(rel_path, content)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_default_public_mcp_fallback_without_catalogs(client: AsyncClient) -> None:
    """Mesmo antes de existir catálogo explícito, POST /mcp funciona como fallback público para skills publicadas."""
    ws_id, headers = await _setup_workspace(client)

    pub_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills",
        json={
            "slug": "docker-fallback-check",
            "name": "Docker Fallback Check",
            "description": "Verifica saúde de containers Swarm.",
            "skill_md": "# Docker Fallback Check\nUse `docker service ls`.",
            "tags": ["docker", "infra"],
            "is_public": True,
        },
        headers=headers,
    )
    assert pub_res.status_code == 201

    priv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills",
        json={
            "slug": "segredo-sem-catalogo",
            "name": "Segredo Interno",
            "description": "Não pode vazar no fallback público.",
            "skill_md": "# Confidencial\nSenha interna.",
            "is_public": False,
        },
        headers=headers,
    )
    assert priv_res.status_code == 201

    # Initialize no /mcp sem catálogo explícito
    init_res = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
        },
    )
    assert init_res.status_code == 200
    init_body = init_res.json()["result"]
    assert init_body["protocolVersion"] == "2025-03-26"
    assert init_body["serverInfo"]["name"] == "skills-hub"

    # Busca no fallback não vaza skill privada
    search_res = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "search_skills", "arguments": {"query": ""}},
        },
    )
    assert search_res.status_code == 200
    parsed = json.loads(search_res.json()["result"]["content"][0]["text"])
    slugs = {item["slug"] for item in parsed["items"]}
    assert "docker-fallback-check" in slugs
    assert "segredo-sem-catalogo" not in slugs


@pytest.mark.asyncio
async def test_skills_hub_zip_public_showcase_and_virtual_mcp(client: AsyncClient) -> None:
    """Valida CRUD completo, import/export .zip (+ anti zip-slip), vitrine pública e MCPs virtuais Read/Write."""
    ws_id, headers = await _setup_workspace(client)

    # 1. Bootstrap inicial
    boot = await client.get(f"/api/v1/workspaces/{ws_id}/skills/bootstrap", headers=headers)
    assert boot.status_code == 200
    assert boot.json()["workspace_id"] == ws_id

    # 2. Criar skill pública + privada
    pub_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills",
        json={
            "slug": "deploy-docker",
            "name": "Deploy Docker Swarm",
            "description": "Orquestra deploy seguro em stacks Docker Swarm.",
            "skill_md": "# Deploy Docker Swarm\nExecute `docker stack deploy` após backup.",
            "tags": ["docker", "devops"],
            "version": "1.2.0",
            "is_public": True,
        },
        headers=headers,
    )
    assert pub_create.status_code == 201
    pub_id = pub_create.json()["id"]

    priv_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills",
        json={
            "slug": "segredo-interno",
            "name": "Runbook Credenciais Internas",
            "description": "Uso exclusivo do time autenticado.",
            "skill_md": "# Runbook Privado\nChave interna protegida.",
            "tags": ["interno"],
            "is_public": False,
        },
        headers=headers,
    )
    assert priv_create.status_code == 201
    priv_id = priv_create.json()["id"]

    # 3. Adicionar arquivo auxiliar references/guide.md na skill pública
    file_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/{pub_id}/files",
        json={
            "path": "references/guide.md",
            "content_text": "# Guia de Referência\nSempre valide `docker service ps`.",
            "mime_type": "text/markdown",
        },
        headers=headers,
    )
    assert file_res.status_code == 201
    assert file_res.json()["path"] == "references/guide.md"

    # 4. Criar catálogos público padrão (`vitrine`) e privado (`equipe-interna`)
    cat_pub = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/catalogs",
        json={
            "slug": "vitrine",
            "name": "Vitrine Rede Pronta",
            "description": "Skills abertas da Rede Pronta",
            "instructions": "INSTRUÇÃO CUSTOMIZADA: priorize deploy seguro em interno.",
            "is_public": True,
            "is_default": True,
            "skill_ids": [pub_id],
        },
        headers=headers,
    )
    assert cat_pub.status_code == 201
    assert cat_pub.json()["mcp_path"] == "/mcp/vitrine"

    cat_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/catalogs",
        json={
            "slug": "equipe-interna",
            "name": "Equipe Interna",
            "description": "Catálogo privado autenticado",
            "instructions": "Somente operadores autorizados.",
            "is_public": False,
            "is_default": False,
            "skill_ids": [pub_id, priv_id],
        },
        headers=headers,
    )
    assert cat_priv.status_code == 201

    # 5. Importar pacote .zip válido e testar download
    valid_zip = _make_skill_zip(
        {
            "minha-skill/SKILL.md": "---\nname: Minha Skill Zip\ndescription: Importada de pacote zip.\n---\n# Minha Skill\nPasso a passo.",
            "minha-skill/scripts/check.sh": "#!/usr/bin/env bash\necho ok\n",
        }
    )
    imp_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/import-zip",
        files={"file": ("minha-skill.zip", valid_zip, "application/zip")},
        data={"is_public": "true"},
        headers=headers,
    )
    assert imp_res.status_code == 201
    imp_body = imp_res.json()
    assert imp_body["imported_files_count"] == 1
    assert imp_body["skill"]["slug"] == "minha-skill-zip"
    imported_id = imp_body["skill"]["id"]

    dl_ws = await client.get(f"/api/v1/workspaces/{ws_id}/skills/{imported_id}/download", headers=headers)
    assert dl_ws.status_code == 200
    assert dl_ws.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(dl_ws.content), "r") as zf:
        names = set(zf.namelist())
        assert "minha-skill-zip/SKILL.md" in names
        assert "minha-skill-zip/scripts/check.sh" in names

    # 6. Rejeitar zip malicioso (Zip Slip ../evil.txt)
    evil_zip = _make_skill_zip(
        {
            "SKILL.md": "# Evil\nTest.",
            "../evil.txt": "boom",
        }
    )
    evil_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/import-zip",
        files={"file": ("evil.zip", evil_zip, "application/zip")},
        headers=headers,
    )
    assert evil_res.status_code in (400, 422)

    # 7. Isolamento da Vitrine Pública (sem autenticação)
    pub_catalog = await client.get("/api/v1/skills/public/catalog")
    assert pub_catalog.status_code == 200
    pub_slugs = {item["slug"] for item in pub_catalog.json()["items"]}
    assert "deploy-docker" in pub_slugs
    assert "minha-skill-zip" in pub_slugs
    assert "segredo-interno" not in pub_slugs

    leak_res = await client.get("/api/v1/skills/public/skills/segredo-interno")
    assert leak_res.status_code == 404

    pub_detail = await client.get("/api/v1/skills/public/skills/deploy-docker")
    assert pub_detail.status_code == 200
    assert "docker stack deploy" in pub_detail.json()["skill_md"]

    pub_aux = await client.get("/api/v1/skills/public/skills/deploy-docker/file", params={"path": "references/guide.md"})
    assert pub_aux.status_code == 200
    assert "docker service ps" in pub_aux.json()["content_text"]

    pub_dl = await client.get("/api/v1/skills/public/skills/deploy-docker/download")
    assert pub_dl.status_code == 200
    assert pub_dl.headers["content-type"] == "application/zip"

    # 8. MCP Virtual Público `/mcp/vitrine` (Streamable HTTP)
    init_pub = await client.post(
        "/mcp/vitrine",
        json={
            "jsonrpc": "2.0",
            "id": 10,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "cli", "version": "1.0"}},
        },
    )
    assert init_pub.status_code == 200
    init_pub_res = init_pub.json()["result"]
    assert init_pub_res["protocolVersion"] == "2025-03-26"
    assert init_pub_res["serverInfo"]["name"] == "skills-vitrine"
    assert "INSTRUÇÃO CUSTOMIZADA" in init_pub_res["instructions"]

    notif_res = await client.post("/mcp/vitrine", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notif_res.status_code == 202

    ping_res = await client.post("/mcp/vitrine", json={"jsonrpc": "2.0", "id": 11, "method": "ping"})
    assert ping_res.status_code == 200
    assert ping_res.json()["result"] == {}

    tools_pub = await client.post("/mcp/vitrine", json={"jsonrpc": "2.0", "id": 12, "method": "tools/list"})
    assert tools_pub.status_code == 200
    pub_tool_names = [t["name"] for t in tools_pub.json()["result"]["tools"]]
    assert pub_tool_names == ["search_skills", "get_skill", "get_skill_file", "download_skill"]

    call_get = await client.post(
        "/mcp/vitrine",
        json={"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "get_skill", "arguments": {"slug": "deploy-docker"}}},
    )
    assert call_get.status_code == 200
    assert "docker stack deploy" in call_get.json()["result"]["content"][0]["text"]

    call_file = await client.post(
        "/mcp/vitrine",
        json={
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {"name": "get_skill_file", "arguments": {"slug": "deploy-docker", "path": "references/guide.md"}},
        },
    )
    assert "docker service ps" in call_file.json()["result"]["content"][0]["text"]

    call_dl = await client.post(
        "/mcp/vitrine",
        json={"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "download_skill", "arguments": {"slug": "deploy-docker"}}},
    )
    assert "/api/v1/skills/public/skills/deploy-docker/download" in call_dl.json()["result"]["content"][0]["text"]

    res_list = await client.post("/mcp/vitrine", json={"jsonrpc": "2.0", "id": 16, "method": "resources/list"})
    uris = {r["uri"] for r in res_list.json()["result"]["resources"]}
    assert "skill://deploy-docker/SKILL.md" in uris
    assert "skill://deploy-docker/references/guide.md" in uris

    res_read_md = await client.post(
        "/mcp/vitrine",
        json={"jsonrpc": "2.0", "id": 17, "method": "resources/read", "params": {"uri": "skill://deploy-docker/SKILL.md"}},
    )
    assert "docker stack deploy" in res_read_md.json()["result"]["contents"][0]["text"]

    res_read_aux = await client.post(
        "/mcp/vitrine",
        json={"jsonrpc": "2.0", "id": 18, "method": "resources/read", "params": {"uri": "skill://deploy-docker/references/guide.md"}},
    )
    assert "docker service ps" in res_read_aux.json()["result"]["contents"][0]["text"]

    prompts_list = await client.post("/mcp/vitrine", json={"jsonrpc": "2.0", "id": 19, "method": "prompts/list"})
    prompt_names = {p["name"] for p in prompts_list.json()["result"]["prompts"]}
    assert "deploy-docker" in prompt_names

    prompt_get = await client.post(
        "/mcp/vitrine",
        json={
            "jsonrpc": "2.0",
            "id": 20,
            "method": "prompts/get",
            "params": {"name": "deploy-docker", "arguments": {"task": "Subir stack"}},
        },
    )
    assert "Subir stack" in prompt_get.json()["result"]["messages"][0]["content"]["text"]

    # 9. MCP Virtual Privado `/mcp/equipe-interna`: sem auth -> 401; read vs write API keys
    unauth_priv = await client.post("/mcp/equipe-interna", json={"jsonrpc": "2.0", "id": 21, "method": "tools/list"})
    assert unauth_priv.status_code == 401

    read_key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "Read Key", "scopes": ["read"]},
        headers=headers,
    )
    assert read_key_res.status_code == 201
    read_key = read_key_res.json()["raw_key"]

    write_key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "Write Key", "scopes": ["read", "write"]},
        headers=headers,
    )
    assert write_key_res.status_code == 201
    write_key = write_key_res.json()["raw_key"]

    wildcard_key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "Wildcard Key", "scopes": ["*"]},
        headers=headers,
    )
    assert wildcard_key_res.status_code == 201
    wildcard_key = wildcard_key_res.json()["raw_key"]

    # Chave somente leitura
    tools_read = await client.post(
        "/mcp/equipe-interna",
        json={"jsonrpc": "2.0", "id": 22, "method": "tools/list"},
        headers={"X-API-Key": read_key},
    )
    assert tools_read.status_code == 200
    assert [t["name"] for t in tools_read.json()["result"]["tools"]] == [
        "search_skills",
        "get_skill",
        "get_skill_file",
        "download_skill",
    ]

    blocked_write = await client.post(
        "/mcp/equipe-interna",
        json={
            "jsonrpc": "2.0",
            "id": 23,
            "method": "tools/call",
            "params": {
                "name": "upsert_skill",
                "arguments": {"slug": "nao-permitida", "skill_md": "# Bloqueada"},
            },
        },
        headers={"X-API-Key": read_key},
    )
    assert blocked_write.status_code == 200
    assert blocked_write.json()["result"]["isError"] is True

    # Chave escrita
    tools_write = await client.post(
        "/mcp/equipe-interna",
        json={"jsonrpc": "2.0", "id": 24, "method": "tools/list"},
        headers={"X-API-Key": write_key},
    )
    write_tool_names = [t["name"] for t in tools_write.json()["result"]["tools"]]
    assert "upsert_skill" in write_tool_names
    assert "upsert_skill_file" in write_tool_names
    assert "delete_skill" in write_tool_names

    up_res = await client.post(
        "/mcp/equipe-interna",
        json={
            "jsonrpc": "2.0",
            "id": 25,
            "method": "tools/call",
            "params": {
                "name": "upsert_skill",
                "arguments": {
                    "slug": "criada-via-mcp",
                    "name": "Skill Via MCP",
                    "description": "Criada remotamente.",
                    "skill_md": "# Skill Via MCP\nInstruções gravadas.",
                    "is_public": False,
                },
            },
        },
        headers={"X-API-Key": write_key},
    )
    assert up_res.json()["result"]["isError"] is False

    up_file = await client.post(
        "/mcp/equipe-interna",
        json={
            "jsonrpc": "2.0",
            "id": 26,
            "method": "tools/call",
            "params": {
                "name": "upsert_skill_file",
                "arguments": {
                    "slug": "criada-via-mcp",
                    "path": "references/extra.md",
                    "content_text": "Conteúdo auxiliar via MCP",
                },
            },
        },
        headers={"X-API-Key": wildcard_key},
    )
    assert up_file.json()["result"]["isError"] is False

    del_res = await client.post(
        "/mcp/equipe-interna",
        json={
            "jsonrpc": "2.0",
            "id": 27,
            "method": "tools/call",
            "params": {"name": "delete_skill", "arguments": {"slug": "criada-via-mcp"}},
        },
        headers={"X-API-Key": write_key},
    )
    assert del_res.json()["result"]["isError"] is False

    # 10. Barramento MCP geral `/api/v1/mcp` deve registrar as ferramentas da fatia skills
    bus_list = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 30, "method": "tools/list"},
        headers={"X-API-Key": write_key},
    )
    assert bus_list.status_code == 200
    bus_tools = {t["name"] for t in bus_list.json()["result"]["tools"]}
    assert "search_skills" in bus_tools
    assert "get_skill" in bus_tools

    bus_call = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 31,
            "method": "tools/call",
            "params": {"name": "search_skills", "arguments": {"query": "docker"}},
        },
        headers={"X-API-Key": write_key},
    )
    assert bus_call.status_code == 200
    assert bus_call.json()["result"].get("isError") is not True


@pytest.mark.asyncio
async def test_skills_blog_crud_public_isolation_mcp_and_seed(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Valida CRUD de artigos do Blog, isolamento na Vitrine Pública, tools MCP internas e seed idempotente."""
    ws_id, headers = await _setup_workspace(client)

    # 1. Criar rascunho e artigo publicado em destaque
    draft_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/articles",
        json={
            "slug": "rascunho-interno",
            "title": "Rascunho Interno",
            "summary": "Não deve vazar na vitrine.",
            "content_md": "# Rascunho\nConteúdo confidencial.",
            "tags": ["interno"],
            "is_published": False,
            "is_featured": False,
        },
        headers=headers,
    )
    assert draft_res.status_code == 201
    draft_id = draft_res.json()["id"]
    assert draft_res.json()["published_at"] is None

    pub_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/skills/articles",
        json={
            "slug": "guia-publico-mcp",
            "title": "Guia Público MCP",
            "summary": "Como conectar no MCP Streamable HTTP.",
            "content_md": "# Guia Público MCP\nUse `url` em `~/.gemini/config/mcp_config.json`.",
            "tags": ["antigravity-cli", "mcp"],
            "is_published": True,
            "is_featured": True,
        },
        headers=headers,
    )
    assert pub_res.status_code == 201
    pub_id = pub_res.json()["id"]
    assert pub_res.json()["published_at"] is not None

    # 2. Bootstrap e listagem administrativa do workspace
    boot = await client.get(f"/api/v1/workspaces/{ws_id}/skills/bootstrap", headers=headers)
    assert boot.status_code == 200
    assert boot.json()["total_articles"] == 2
    assert boot.json()["published_articles"] == 1
    assert len(boot.json()["articles"]) == 2

    # Atualizar rascunho via PUT sem perder integridade e validar leitura admin
    upd_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/skills/articles/{draft_id}",
        json={"summary": "Resumo atualizado do rascunho"},
        headers=headers,
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["summary"] == "Resumo atualizado do rascunho"

    # 3. Vitrine Pública expõe apenas publicados, oculta rascunhos (404) e incrementa leituras
    pub_list = await client.get("/api/v1/skills/public/articles")
    assert pub_list.status_code == 200
    pub_slugs = {item["slug"] for item in pub_list.json()["items"]}
    assert "guia-publico-mcp" in pub_slugs
    assert "rascunho-interno" not in pub_slugs

    draft_leak = await client.get("/api/v1/skills/public/articles/rascunho-interno")
    assert draft_leak.status_code == 404

    read1 = await client.get("/api/v1/skills/public/articles/guia-publico-mcp")
    assert read1.status_code == 200
    assert read1.json()["view_count"] == 1
    assert "mcp_config.json" in read1.json()["content_md"]

    read2 = await client.get("/api/v1/skills/public/articles/guia-publico-mcp")
    assert read2.status_code == 200
    assert read2.json()["view_count"] == 2

    # Catálogo público da Home já inclui featured_articles
    catalog_res = await client.get("/api/v1/skills/public/catalog")
    assert catalog_res.status_code == 200
    featured_slugs = {item["slug"] for item in catalog_res.json()["featured_articles"]}
    assert "guia-publico-mcp" in featured_slugs
    assert "rascunho-interno" not in featured_slugs

    # 4. MCP público `/mcp` da Vitrine continua enxuto (sem tools de blog)
    vitrine_tools_res = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert vitrine_tools_res.status_code == 200
    vitrine_tools = {t["name"] for t in vitrine_tools_res.json()["result"]["tools"]}
    assert "list_skill_articles" not in vitrine_tools
    assert "upsert_skill_article" not in vitrine_tools

    # 5. Barramento interno `/api/v1/mcp` expõe tools de blog (Read/Write)
    write_key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "Blog Agent Key", "scopes": ["read", "write"]},
        headers=headers,
    )
    assert write_key_res.status_code == 201
    write_headers = {"X-API-Key": write_key_res.json()["raw_key"]}

    bus_tools_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        headers=write_headers,
    )
    assert bus_tools_res.status_code == 200
    bus_tool_names = {t["name"] for t in bus_tools_res.json()["result"]["tools"]}
    for expected_tool in (
        "list_skill_articles",
        "get_skill_article",
        "upsert_skill_article",
        "delete_skill_article",
    ):
        assert expected_tool in bus_tool_names

    mcp_upsert = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "upsert_skill_article",
                "arguments": {
                    "slug": "artigo-via-mcp",
                    "title": "Artigo via MCP",
                    "summary": "Criado pelo barramento interno.",
                    "content_md": "# Artigo MCP\nPublicado automaticamente.",
                    "tags": ["mcp"],
                    "is_published": True,
                    "is_featured": False,
                },
            },
        },
        headers=write_headers,
    )
    assert mcp_upsert.status_code == 200
    assert mcp_upsert.json()["result"].get("isError") is not True

    mcp_get = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_skill_article", "arguments": {"slug": "artigo-via-mcp"}},
        },
        headers=write_headers,
    )
    assert mcp_get.status_code == 200
    assert "Artigo MCP" in mcp_get.json()["result"]["content"][0]["text"]

    mcp_del = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "delete_skill_article", "arguments": {"slug": "artigo-via-mcp"}},
        },
        headers=write_headers,
    )
    assert mcp_del.status_code == 200
    assert mcp_del.json()["result"].get("isError") is not True

    # 6. Seed idempotente dos 3 artigos do Antigravity CLI
    first_seed = await seed_antigravity_cli_articles(db_session, uuid.UUID(ws_id))
    assert len(first_seed) == 3
    assert all(row["action"] == "created" for row in first_seed)

    second_seed = await seed_antigravity_cli_articles(db_session, uuid.UUID(ws_id))
    assert len(second_seed) == 3
    assert all(row["action"] == "updated" for row in second_seed)

    after_seed = await client.get("/api/v1/skills/public/articles")
    assert after_seed.status_code == 200
    after_slugs = {item["slug"] for item in after_seed.json()["items"]}
    assert "como-conectar-skills-hub-mcp-antigravity-cli" in after_slugs
    assert "como-instalar-pacotes-skill-md-localmente-antigravity-cli" in after_slugs
    assert "como-usar-e-criar-skills-eficientes-no-agy-cli" in after_slugs
    assert len(after_slugs) == 4

    # 7. Excluir artigo via DELETE REST
    del_rest = await client.delete(
        f"/api/v1/workspaces/{ws_id}/skills/articles/{pub_id}",
        headers=headers,
    )
    assert del_rest.status_code == 204
