import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import User
from src.slices.knowledge.embeddings import (
    calculate_cosine_similarity,
    chunk_text,
    generate_embedding,
)
from src.slices.knowledge.service import (
    create_knowledge_document,
    delete_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
    semantic_search,
)
from src.slices.workspaces.models import Workspace


async def _create_test_workspace(db_session: AsyncSession, name: str = "Knowledge WS") -> uuid.UUID:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"knowledge_{suffix}@softforge.com",
        full_name="Knowledge Test User",
    )
    db_session.add(user)
    await db_session.flush()
    workspace = Workspace(
        name=name,
        slug=f"knowledge-{suffix}",
        owner_id=user.id,
    )
    db_session.add(workspace)
    await db_session.flush()
    return workspace.id


def test_chunk_and_embedding_utilities() -> None:
    """Valida segmentação contextual de texto e propriedades dos vetores de embedding."""
    # 1. Teste de chunking
    text = (
        "O SoftForge é uma plataforma moderna para desenvolvimento acelerado de SaaS.\n\n"
        "Ele utiliza arquitetura em fatias verticais para manter o código limpo e desacoplado.\n\n"
        "Com suporte nativo a agentes de IA e PostgreSQL com pgvector, permite busca semântica de alta performance."
    )
    chunks = chunk_text(text, max_chunk_size=120, overlap=20)
    assert len(chunks) >= 2
    assert all(len(c) > 0 for c in chunks)

    # 2. Teste de geração de embeddings (1536 dimensões normalizadas)
    v1 = generate_embedding("Pagamento via cartão de crédito e boleto bancário")
    v2 = generate_embedding("Como pagar minha fatura com cartão ou boleto?")
    v3 = generate_embedding("Receita culinária de sobremesa de morango")

    assert len(v1) == 1536
    assert len(v2) == 1536

    # Similaridade entre termos relacionados deve ser significativamente maior que termos não relacionados
    sim_related = calculate_cosine_similarity(v1, v2)
    sim_unrelated = calculate_cosine_similarity(v1, v3)
    assert sim_related > sim_unrelated


@pytest.mark.asyncio
async def test_create_and_list_knowledge_documents(db_session: AsyncSession) -> None:
    """Verifica persistência de documento, fatiamento e consulta de chunks no banco de dados."""
    workspace_id = await _create_test_workspace(db_session, "Knowledge Docs WS")
    content = "Capítulo 1: Autenticação com JWT e MFA.\n\nCapítulo 2: Controle de acesso baseado em papéis (RBAC)."

    doc = await create_knowledge_document(
        session=db_session,
        workspace_id=workspace_id,
        title="Guia de Segurança SoftForge",
        content=content,
        source_type="raw_text",
    )

    assert doc.title == "Guia de Segurança SoftForge"
    assert doc.workspace_id == workspace_id
    assert doc.status == "indexed"
    assert doc.chunks_count >= 1
    assert doc.char_count == len(content)

    # Listagem
    items, total = await list_knowledge_documents(db_session, workspace_id)
    assert total == 1
    assert items[0].id == doc.id

    # Busca com filtro de título
    filtered, f_total = await list_knowledge_documents(db_session, workspace_id, search="Segurança")
    assert f_total == 1

    notFound, nf_total = await list_knowledge_documents(db_session, workspace_id, search="Inexistente")
    assert nf_total == 0

    # Busca por ID direto
    fetched = await get_knowledge_document(db_session, doc.id, workspace_id)
    assert fetched is not None
    assert fetched.title == "Guia de Segurança SoftForge"

    # Exclusão via service
    del_ok = await delete_knowledge_document(db_session, doc.id, workspace_id)
    assert del_ok is True

    # Confirma exclusão
    assert await get_knowledge_document(db_session, doc.id, workspace_id) is None


@pytest.mark.asyncio
async def test_semantic_search_and_tenant_isolation(db_session: AsyncSession) -> None:
    """Verifica busca semântica por similaridade vetorial e isolamento estrito entre workspaces."""
    ws_empresa_a = await _create_test_workspace(db_session, "Empresa A")
    ws_empresa_b = await _create_test_workspace(db_session, "Empresa B")

    # Documentos da Empresa A
    await create_knowledge_document(
        session=db_session,
        workspace_id=ws_empresa_a,
        title="FAQ Financeiro",
        content="Aceitamos pagamentos via Pix com desconto de 5%, cartão de crédito em até 12x e boleto.",
    )
    await create_knowledge_document(
        session=db_session,
        workspace_id=ws_empresa_a,
        title="Horários de Atendimento",
        content="Nosso suporte técnico atende de segunda a sexta-feira, das 08h00 às 18h00.",
    )

    # Documento confidencial da Empresa B
    await create_knowledge_document(
        session=db_session,
        workspace_id=ws_empresa_b,
        title="Fórmula Secreta B",
        content="A fórmula confidencial do produto Alfa contém composto químico patenteado número 9988.",
    )

    # 1. Busca semântica no Workspace A por assunto financeiro
    results_a = await semantic_search(
        session=db_session,
        workspace_id=ws_empresa_a,
        query="Como funciona o pagamento com Pix e parcelamento no cartão?",
        top_k=2,
    )
    assert len(results_a) >= 1
    top_match = results_a[0]
    assert top_match["document_title"] == "FAQ Financeiro"
    assert "Pix" in top_match["content"]
    assert top_match["similarity"] > 0.4

    # 2. Teste de isolamento multi-tenant: Empresa A tenta buscar o segredo da Empresa B
    leak_attempt = await semantic_search(
        session=db_session,
        workspace_id=ws_empresa_a,
        query="composto químico patenteado fórmula confidencial produto Alfa",
        top_k=5,
    )
    # Nenhum documento da Empresa B pode vazar nos resultados da Empresa A
    assert not any(item["document_title"] == "Fórmula Secreta B" for item in leak_attempt)

    # Com threshold exigente de similaridade, nenhum resultado irrelevante da Empresa A é retornado
    leak_filtered = await semantic_search(
        session=db_session,
        workspace_id=ws_empresa_a,
        query="composto químico patenteado fórmula confidencial produto Alfa",
        top_k=5,
        threshold=0.8,
    )
    assert len(leak_filtered) == 0

    # 3. Empresa B buscando seu próprio documento encontra normalmente
    results_b = await semantic_search(
        session=db_session,
        workspace_id=ws_empresa_b,
        query="composto químico patenteado fórmula confidencial",
        top_k=1,
    )
    assert len(results_b) == 1
    assert results_b[0]["document_title"] == "Fórmula Secreta B"


@pytest.mark.asyncio
async def test_knowledge_api_and_rbac(client: AsyncClient) -> None:
    """Verifica endpoints REST de ingestão, busca semântica e proteção RBAC por papel."""
    # 1. Usuário cria workspace (torna-se Owner)
    owner_email = f"ai_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "AI Owner"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "AI Knowledge Workspace", "slug": f"ai-knowledge-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_res.json()["id"]

    # 2. Ingestão de documento via API (201 Created)
    doc_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge/documents",
        json={
            "title": "Manual de Onboarding",
            "content": "Bem-vindo ao SoftForge! Para configurar seu ambiente, instale o Docker e execute docker compose up.",
            "source_type": "faq",
        },
        headers=headers,
    )
    assert doc_res.status_code == 201
    doc_data = doc_res.json()
    doc_id = doc_data["id"]
    assert doc_data["title"] == "Manual de Onboarding"
    assert doc_data["chunks_count"] >= 1

    # 3. Consulta de documentos
    list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/knowledge/documents",
        headers=headers,
    )
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1

    # 4. Busca Semântica via API
    search_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge/search",
        json={"query": "Como configurar meu ambiente com Docker?", "top_k": 3},
        headers=headers,
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total_found"] >= 1
    assert "Docker" in search_data["results"][0]["content"]

    # 5. Outro usuário sem acesso ao workspace tenta consultar (403 Forbidden)
    stranger_email = f"stranger_ai_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": stranger_email, "password": "Password123!", "full_name": "Stranger AI"},
    )
    stranger_login = await client.post(
        "/api/v1/auth/login",
        json={"email": stranger_email, "password": "Password123!"},
    )
    stranger_headers = {"Authorization": f"Bearer {stranger_login.json()['access_token']}"}

    forbidden_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/knowledge/search",
        json={"query": "Docker", "top_k": 1},
        headers=stranger_headers,
    )
    assert forbidden_res.status_code == 403

    # 6. Exclusão de documento pelo Owner (204 No Content)
    del_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/knowledge/documents/{doc_id}",
        headers=headers,
    )
    assert del_res.status_code == 204

    # Confirma que a lista agora está vazia
    empty_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/knowledge/documents",
        headers=headers,
    )
    assert empty_res.json()["total"] == 0
