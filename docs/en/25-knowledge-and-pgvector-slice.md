# Vertical Slice: Knowledge Base & pgvector (RAG)

> **High-dimensional vector storage (1536d), high-performance HNSW index, contextual text chunking, and native multi-tenant semantic search.**

---

## 1. Slice Overview

The `knowledge` slice (`apps/api/src/slices/knowledge/`) integrates **`pgvector`** directly into SoftForge's PostgreSQL database, eliminating the need to maintain external vector databases such as Pinecone, Qdrant, or Chroma.

### Key Capabilities:
- **Strict Multi-Tenancy (Workspace Isolation):** Every indexed chunk strictly belongs to a `workspace_id`. Semantic search queries filter by workspace first, guaranteeing zero data leakage across tenants.
- **HNSW (*Hierarchical Navigable Small World*) Index:** Configured in Alembic migration with `vector_cosine_ops` for sub-5ms similarity retrieval.
- **Automated Text Chunking:** Long documents are segmented preserving paragraph and sentence boundaries, with contextual overlap to avoid loss of meaning across boundaries.
- **Normalized 1536-Dimensional Embeddings:** Compatible with modern foundation models (OpenAI, Gemini, Ollama), including a deterministic local generator for offline development and fast CI test suites.
- **RBAC Protection:** Ingesting and deleting documents requires Workspace Admin privileges (`WorkspaceRole.ADMIN`), while semantic search is open to all workspace members and autonomous AI agents.

---

## 2. Architecture & Flow Diagram

```mermaid
flowchart TD
    subgraph Client["User / AI Agent / WhatsApp Bot"]
        A[Natural Language Query]
    end

    subgraph API["FastAPI (knowledge slice)"]
        B[POST /knowledge/search]
        C[Generate Query Embedding]
    end

    subgraph PostgreSQL["PostgreSQL 16 with pgvector"]
        D[(knowledge_chunks)]
        E["HNSW Index (Cosine Distance)"]
        F["WHERE workspace_id = :ws_id<br/>ORDER BY embedding <=> :query_vec"]
    end

    A --> B
    B --> C
    C --> F
    F --> D
    D --> E
    F -->|Top K Closest Matches| B
    B -->|Ranked Chunks with Similarity Score| A
```

---

## 3. Available Endpoints

All endpoints are hosted under `/api/v1/workspaces/{workspace_id}/knowledge`:

| Method | Path | Min Role | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/documents` | `ADMIN` | Ingest, chunk, and vectorize a document into pgvector. |
| `GET` | `/documents` | `VIEWER` | Paginated listing of documents with chunking metrics. |
| `GET` | `/documents/{id}` | `VIEWER` | Get details and metadata of an indexed document. |
| `DELETE` | `/documents/{id}` | `ADMIN` | Delete document and cascade-purge all its vector chunks. |
| `POST` | `/search` | `VIEWER` | Semantic similarity search with top_k and threshold. |

---

## 4. Infrastructure & Docker

PostgreSQL in `docker-compose.yml` uses:

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
```

Alembic migration `0016_add_knowledge_slice_and_pgvector.py` automatically runs `CREATE EXTENSION IF NOT EXISTS vector;` and provisions the HNSW indexes.
