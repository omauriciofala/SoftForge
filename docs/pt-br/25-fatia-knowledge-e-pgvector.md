# Fatia Vertical: Base de Conhecimento & pgvector (RAG)

> **Armazenamento vetorial multidimensional (1536d), índice HNSW de alta performance, segmentação contextual (chunking) e busca semântica multi-tenant nativa.**

---

## 1. Visão Geral da Fatia

A fatia `knowledge` (`apps/api/src/slices/knowledge/`) integra o **`pgvector`** diretamente ao PostgreSQL do SoftForge, eliminando a necessidade de contratar e manter bancos vetoriais externos (Pinecone, Qdrant ou Chroma).

### Principais Funcionalidades:
- **Multi-Tenancy Estrito (Isolamento por Workspace):** Todo chunk indexado pertence obrigatoriamente a um `workspace_id`. Consultas semânticas filtram primeiro pelo workspace, impedindo vazamento de dados entre empresas.
- **Índice HNSW (*Hierarchical Navigable Small World*):** Configurado na migration Alembic com `vector_cosine_ops` para respostas de busca vetorial em tempo real (< 5ms).
- **Segmentação Automática (Chunking Contextual):** Textos longos são divididos preservando parágrafos e sentenças, com sobreposição (*overlap*) para evitar perda de contexto nas fronteiras.
- **Embeddings Normalizados (1536 Dimensões):** Padrão compatível com modelos modernos (OpenAI, Gemini, Ollama), com gerador determinístico local para testes sem custos de API externa.
- **Controle de Acesso RBAC:** Ingestão e exclusão de documentos exigem papel mínimo de Administrador (`WorkspaceRole.ADMIN`), enquanto consultas semânticas estão disponíveis para todos os membros e agentes de IA do workspace.

---

## 2. Diagrama de Fluxo e Arquitetura

```mermaid
flowchart TD
    subgraph Cliente["Cliente / Agente de IA / WhatsApp"]
        A[Pergunta em Linguagem Natural]
    end

    subgraph API["FastAPI (Slice knowledge)"]
        B[POST /knowledge/search]
        C[Geração de Embedding da Query]
    end

    subgraph PostgreSQL["PostgreSQL 16 com pgvector"]
        D[(knowledge_chunks)]
        E["Índice HNSW (Cosseno)"]
        F["WHERE workspace_id = :ws_id<br/>ORDER BY embedding <=> :query_vec"]
    end

    A --> B
    B --> C
    C --> F
    F --> D
    D --> E
    F -->|Top K mais próximos| B
    B -->|Chunks Semânticos com Score| A
```

---

## 3. Endpoints Disponíveis

Todos os endpoints operam sob o prefixo `/api/v1/workspaces/{workspace_id}/knowledge`:

| Método | Rota | Papel Mínimo | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/documents` | `ADMIN` | Ingestão, fatiamento em chunks e vetorização de documento. |
| `GET` | `/documents` | `VIEWER` | Listagem paginada dos documentos com métricas de chunks. |
| `GET` | `/documents/{id}` | `VIEWER` | Detalhes de um documento específico. |
| `DELETE` | `/documents/{id}` | `ADMIN` | Exclusão do documento e purga em cascata de seus vetores. |
| `POST` | `/search` | `VIEWER` | Busca semântica por similaridade de cosseno com top_k e threshold. |

### Exemplo de Requisição de Busca Semântica:
```json
POST /api/v1/workspaces/a1b2c3d4-.../knowledge/search
{
  "query": "Como posso solicitar o cancelamento ou estorno da compra?",
  "top_k": 3,
  "threshold": 0.6
}
```

### Exemplo de Resposta:
```json
{
  "query": "Como posso solicitar o cancelamento ou estorno da compra?",
  "results": [
    {
      "chunk_id": "f8e21901-...",
      "document_id": "c3d19482-...",
      "document_title": "Políticas de Reembolso",
      "content": "Para solicitar cancelamento ou estorno, envie mensagem no suporte em até 7 dias corridos após a contratação...",
      "chunk_index": 0,
      "similarity": 0.8924
    }
  ],
  "total_found": 1
}
```

---

## 4. Integração com Outras Fatias do SoftForge

1. **WhatsApp & Atendimento Automático (`src/slices/whatsapp`):**
   - Ao receber mensagens de clientes no webhook do WhatsApp, o bot pode consultar a função `semantic_search(session, workspace_id, mensagem)` para recuperar o contexto exato do FAQ antes de montar a resposta do LLM.
2. **Tarefas de IA & MCP (`src/slices/dev_tasks`):**
   - Agentes autônomos podem pesquisar documentações internas e manuais arquiteturais salvos na base de conhecimento.
3. **Storage (`src/slices/storage`):**
   - Suporte a vinculação do documento indexado ao `file_id` do arquivo original no Storage.

---

## 5. Infraestrutura & Docker

A imagem padrão do PostgreSQL no `docker-compose.yml` e `docker-compose.prod.yml` foi atualizada para:

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
```

A migration Alembic `0016_add_knowledge_slice_and_pgvector.py` executa automaticamente `CREATE EXTENSION IF NOT EXISTS vector;` e provisiona os índices HNSW.
