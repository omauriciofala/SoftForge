# Guia de Início Rápido (Quickstart)

> **SoftForge v1.0+** — Framework Fullstack AI-Native & Plataforma Modular Multi-App  
> *Do zero à sua primeira fatia vertical auto-descoberta, auditada em Rust e integrada ao MCP em poucos minutos.*

---

## 1. Visão Geral e Pré-requisitos

O **SoftForge** é um ecossistema Fullstack **AI-Native** construído sobre **Vertical Slice Architecture** (Fatias Verticais Autônomas), projetado para ser operado em paridade por desenvolvedores humanos e agentes autônomos (**Antigravity CLI (`agy`)** e **Hermes Agent**).

Antes de iniciar, certifique-se de possuir no ambiente:
- **Python 3.12+** (FastAPI, SQLAlchemy 2.0 Async, Pydantic v2, Alembic)
- **Node.js 20+** (React 18, Vite, TypeScript, Tailwind CSS, TanStack Query, `@xterm/xterm`)
- **PostgreSQL 16 + `pgvector`** (produção/homologação via Docker) ou **SQLite in-memory** (execução instantânea de testes)
- **Rust CLI (`sf`)**: binário nativo em `tools/sf-cli/target/release/sf` para auditoria estática de Design System e fatias em `< 5ms`

---

## 2. Ambientes e Fluxo `Dev-First`

O desenvolvimento acontece na máquina de quem programa, com Docker, e só chega à **Produção** pelo código da branch `master` no GitHub:

| Ambiente | URL | Arquivos (`REPO_ROOT`) |
| :--- | :--- | :--- |
| **Desenvolvimento** | `http://localhost:5173` | dentro do container, descartável |
| **Produção** | `https://sf.exemplo.com` | `/var/repo/sf.exemplo.com` |

### Subindo ou Atualizando o Ambiente Local / Docker
```bash
# 1. Configurar variáveis de ambiente (apenas na 1ª vez):
cp .env.example .env

# 2. Subir containers de desenvolvimento:
docker compose up -d
```

---

## 3. Criando uma Nova Fatia Vertical em 2 Minutos (Auto-Descoberta)

No SoftForge, **você não precisa editar arquivos centrais de rotas** (`main.py` ou `DashboardLayout.tsx`). Tanto o backend quanto o frontend descobrem novas fatias automaticamente:

1. **Gerar o esqueleto da fatia:**
```bash
python3 tools/scripts/slice_scaffold.py --name contracts
```

Isso cria a estrutura completa em `apps/api/src/slices/contracts/`:
- `models.py` — Tabelas SQLAlchemy 2.0 Async (descobertas automaticamente por `src/core/discovery.py`)
- `schemas.py` — Contratos OpenAPI 3.1 & DTOs Pydantic v2
- `service.py` — Regras de negócio puras e isoladas por `workspace_id`
- `router.py` — Rotas HTTP com RBAC declarativo (`require_workspace_role`)
- `mcp.py` — *(Opcional)* Tools MCP auto-descobertas pelo Servidor MCP Nativo (`/mcp`)
- `tests/test_contracts_slice.py` — Testes de integração isolados em memória

2. **Criar Metadados (`meta.ts`) e View (`*View.tsx`) no Frontend (`apps/web/src/features/<fatia>/`):**
Declare `FEATURE_META` em `meta.ts` (descoberta síncrona da Sidebar/SubNav) e reexporte `export { FEATURE_META } from "./meta";` na `*View.tsx`. O `apps/web/src/features/registry.tsx` registra a rota automaticamente com *code-splitting* sob demanda (`React.lazy`).

3. **Rodar o Pipeline Determinístico de Guardrails (`verify.py`):**
```bash
./tools/sf-cli/target/release/sf audit-design
python3 tools/scripts/verify.py
```

O `verify.py` executa em sequência:
- **Auditoria Estática em Rust (`sf audit-design`)** em `< 5ms` (valida conformidade com `DESIGN.md` e estrutura das fatias)
- **Exportação a frio do OpenAPI 3.1 (`export_openapi.py`)**
- **Testes de Integração do Backend (`pytest`) e Ferramentas (`tools/tests`)**
- **Validação DDL de Migrações Alembic (`migrate.py sql`)**
- **Linters e Typecheck (`ruff`, `tsc`, `eslint`, `vitest`)**

---

## 4. Ecossistema de Aplicativos e Fatias Nativas

O SoftForge já entrega prontos para uso:
- **Core & Governança:** Multi-Workspaces & RBAC (`/membros`), Servidor MCP Nativo (`/mcp`), Base de Conhecimento Vetorial (`/conhecimento` com `pgvector`), Design System Tabler (`/design-system`), Aparência White-Label (`/temas` e `/empresa`) e Auditoria Flight Recorder (`/auditoria`).
- **App `Agêntico` (`/app/agentico/*`):** Central integrada de Engenharia Assistida por IA reunindo **Tarefas** (`/app/agentico/tarefas/todas` + `dev_tasks.py`), **Hermes Agent TUI** (`/app/agentico/hermes`), **Gemini / Antigravity CLI (`agy`)** (`/app/agentico/agy`), **Console Web PTY** (`/app/agentico/console`), **Comandos Rápidos** (`/app/agentico/comandos`) e **Perfis & Diretórios** (`/app/agentico/perfis`).
- **App `Arquivos` (`/app/arquivos/inicio`):** Gerenciador completo de arquivos e pastas estilo FileBrowser Quantum + Obsidian (`Meus Arquivos`, `Compartilhados`, `Anexos de Módulos`, `Links Externos`, `Lixeira`), código curto **`ARQ-XXXX`** para agentes MCP e pipeline WebP + Crop.
- **App `Docs` (`/doc/*` e `https://docs.exemplo.com`):** Base de conhecimento editorial inspirada no BookStack (Estantes, Livros M:N, Capítulos, Páginas Markdown versionadas com histórico/restauração e Hub `Arquivos`), além do **Manual do Desenvolvedor** (`/developers`), Referência Interativa **Scalar** (`/developers/referencia`), guia dos 5 agentes MCP e feeds `/llms.txt` / `/llms-full.txt`.
- **Apps de Negócio (ERP & CRM):** **Pessoas** (`/app/pessoas/*`), **Suprimentos & Estoque P1/P2/P3** (`/app/suprimentos/*`), **Finanças** (`/app/financas/*`), **Atendimento & Chamados** (`/app/tickets/*`), **Conversa Omnichannel** (`/app/conversa/*`) e **Chat IA** (`/app/chat-ia/*`).
