# SoftForge

> **Framework Fullstack AI-Native, Multi-Tenant & Fábrica Modular de Sistemas**  
> *Vertical Slice Architecture • Autodiscovery Total • Design System Canônico Tabler • MCP Nativo • Docker-First*

---

## 🚀 Sobre o SoftForge

O **SoftForge** é um framework SaaS multi-tenant e fábrica modular de software concebido para que desenvolvedores e **agentes autônomos de IA** construam, evoluam e operem aplicações fullstack com alta velocidade, tipagem estrita e baixo acoplamento.

### Pilares Arquiteturais (série `v2.x`)
- **Vertical Slice Architecture & Autodiscovery Total (*Deletion Test*):** Cada domínio agrupa contratos (`schemas.py`), modelos (`models.py`), regras (`service.py`), rotas (`router.py`), tools MCP (`mcp.py`) e testes (`tests/`) em [`apps/api/src/slices/`](apps/api/src/slices/), além de módulos lazy (`meta.ts`, `*Api.ts`, `*View.tsx` e `settings.tsx` opcional) em [`apps/web/src/features/`](apps/web/src/features/), descobertos automaticamente por [`apps/api/src/core/discovery.py`](apps/api/src/core/discovery.py) e [`apps/web/src/features/registry.tsx`](apps/web/src/features/registry.tsx).
- **Design System Canônico Tabler ([`DESIGN.md`](DESIGN.md) + `sf audit-design`):** Fonte única da verdade visual com catálogo versionado em [`apps/web/src/components/ui/registry.json`](apps/web/src/components/ui/registry.json), validada em `< 200ms` pelo CLI nativo em Rust ([`tools/sf-cli/`](tools/sf-cli/)), garantindo componentes padronizados em [`apps/web/src/components/ui/`](apps/web/src/components/ui/), ícones `@tabler/icons-react` e White-Labeling por tenant.
- **Servidor MCP Nativo ([`apps/api/src/slices/mcp/`](apps/api/src/slices/mcp/)):** Barramento JSON-RPC 2.0 (`/api/v1/mcp`) com autodiscovery de ferramentas por fatia, RBAC multi-tenant e catálogo tipado para integração direta com agentes de IA.
- **Hub Único de Arquivos (`ARQ-XXXX` — [`apps/api/src/slices/storage/`](apps/api/src/slices/storage/)):** Consolidação transversal de anexos de todos os módulos com deduplicação binária `SHA-256`, miniaturas WebP e controle de visibilidade por workspace.
- **SoftForge WhatsApp API ([`services/whatsapp-gateway/`](services/whatsapp-gateway/)):** Motor nativo `whatsmeow` em Go (`CGO_ENABLED=0`) com persistência criptográfica Signal E2E em PostgreSQL (`schema whatsmeow`), Fan-Out Multi-Webhook assíncrono (`Arq`) e API M2M para sistemas consumidores.
- **Fábrica de Projetos ([`tools/scripts/prune_slices.py`](tools/scripts/prune_slices.py)):** Provisionamento de projetos derivados a partir do núcleo com poda cirúrgica de fatias opcionais e consolidação automática de baseline Alembic.
- **Guardrails Determinísticos ([`tools/scripts/verify.py`](tools/scripts/verify.py)):** Pipeline unificado validando `sf audit-design`, integridade do catálogo UI, contrato OpenAPI 3.1 (`apps/api/openapi.json`), `pytest` assíncrono, migrações SQL offline, `ruff`, `mypy`, `tsc --noEmit`, `eslint --max-warnings 0` e `vitest`.

---

## 🛰️ Arquitetura: API Headless + Frontends Independentes

O SoftForge também opera como **backend headless** para aplicações com frontend próprio. Cada frontend independente (SPA separada em React, Tailwind ou outra stack) consome as fatias REST/WebSocket expostas em [`apps/api/src/slices/`](apps/api/src/slices/) sobre a mesma camada de autenticação, multi-tenancy (`workspace_id`), RBAC, auditoria, storage e MCP.

- **Painel Principal (`apps/web/`):** Módulos core e operacionais da plataforma no sistema visual [`DESIGN.md`](DESIGN.md) (`/d/sf-design`), incluindo Estúdio Visual, Playground e Raio-X AST.
- **Frontends Independentes:** Podem adotar o sistema tipográfico monocromático [`SWISS_DESIGN.md`](SWISS_DESIGN.md) (`/d/suico-design`) ou design próprio, sincronizando componentes via [`apps/web/src/components/ui/registry.json`](apps/web/src/components/ui/registry.json) e declarando metadados de governança em `deploy/satellites.json`.

---

## 🌿 Branch e Versões

- **`master`:** única branch do repositório. É sempre o desenvolvimento.
- **Tag `vX.Y`** (ex.: `v2.0`): é o que está em produção. A mesma tag avança a cada promoção, então atualize a cópia local com `git fetch --tags --force`.

As regras de desenvolvimento para pessoas e agentes de IA estão no [`AGENTS.md`](AGENTS.md).

---

## 🧱 Estrutura do Repositório

```text
├── .agents/                    # Regras e skills especializadas da stack para agentes de IA
├── AGENTS.md                   # Diretrizes mestras e invariantes arquiteturais do framework
├── CONTRIBUTING.md             # Guia de contribuição e fluxo de Pull Requests
├── DESIGN.md                   # Especificação canônica do Design System (Padrão Tabler)
├── SWISS_DESIGN.md             # Especificação de Design Suíço para frontends independentes
├── SECURITY.md                 # Política de reporte privado de vulnerabilidades
├── apps/
│   ├── api/                    # Backend FastAPI + Pydantic v2 + SQLAlchemy 2.0 Async + Arq + pgvector
│   └── web/                    # Frontend React + TypeScript + Vite + TanStack Query v5 + Radix UI
├── services/
│   └── whatsapp-gateway/       # Microsserviço WhatsApp em Go (whatsmeow + PostgreSQL schema)
├── docker/                     # Stacks de desenvolvimento e de produção, comando e documentação
├── deploy/                     # Publicação do agy1, Caddy e manifesto de satélites
├── scripts/                    # Scripts operacionais nativos do framework
├── staging/                    # Quarentena de engenharia reversa e templates de ETL
├── tools/
│   ├── scripts/                # Automação (verify.py, slice_scaffold.py, prune_slices.py, dev_tasks.py)
│   └── sf-cli/                 # Auditor estático nativo em Rust (sf audit-design)
└── docker-compose.yml          # Base da publicação do agy1 (não usar para desenvolver)
```

---

## ⚡ Operação Rápida

### 1. Subir Ambiente Local (Docker Compose)
```bash
bash docker/dev.sh up
```
- **Aplicação Web local:** `http://localhost:5173` ([`apps/web/`](apps/web/))
- **Manual do Desenvolvedor integrado (`App Docs`):** `http://localhost:5173/developers` ([`apps/api/src/slices/docs/`](apps/api/src/slices/docs/))
- **Especificação OpenAPI 3.1:** `http://localhost:3012/api/v1/openapi.json` (`apps/api/openapi.json`, gerado por `python3 tools/scripts/export_openapi.py`)
- **Servidor MCP Nativo (JSON-RPC 2.0):** `http://localhost:3012/api/v1/mcp` ([`apps/api/src/slices/mcp/`](apps/api/src/slices/mcp/))
- **SoftForge WhatsApp API:** `http://localhost:3012/api/wa/instance/status` ([`services/whatsapp-gateway/`](services/whatsapp-gateway/))

### 2. Criar uma Nova Fatia Vertical Fullstack
```bash
python3 tools/scripts/slice_scaffold.py --name work_orders
python3 tools/scripts/migrate.py makemigrations "add work_orders"
```
Gera automaticamente a fatia Python (`apps/api/src/slices/work_orders/`) e a feature React lazy (`apps/web/src/features/work_orders/{meta.ts,workOrderApi.ts,WorkOrdersView.tsx}`) pronta para o `sf audit-design`.

### 3. Executar Guardrails e Suíte de Testes (`Postgres` × `Loop Rápido`)

O pipeline completo ([`tools/scripts/verify.py`](tools/scripts/verify.py)) suporta `--test-db {auto,postgres,sqlite}` e usa **PostgreSQL 16 + pgvector** (`softforge_sandbox_test`) por padrão sempre que o sandbox local está ativo:

```bash
# Guardrail completo em PostgreSQL 16 + pgvector (recomendado antes de entregar)
bash docker/dev.sh up \
  && python3 tools/scripts/verify.py --test-db postgres \
  && bash docker/dev.sh down

# Loop rápido em SQLite in-memory (fallback explícito — não cobre Postgres/pgvector)
python3 tools/scripts/verify.py --test-db sqlite
```

Consulte detalhes de operação em [`docker/README.md`](docker/README.md).

### 4. Podar Fatias para um Novo Projeto Derivado
```bash
python3 tools/scripts/prune_slices.py --list
python3 tools/scripts/prune_slices.py --minimal --dry-run
```

---

## 🤝 Contribuição, Segurança e Licença
- **Como contribuir:** [`CONTRIBUTING.md`](CONTRIBUTING.md) e [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- **Política de segurança:** [`SECURITY.md`](SECURITY.md)
- **Licença:** Distribuído sob a licença [MIT](LICENSE)
- **Código-fonte do Framework:** [`https://github.com/omauriciofala/SoftForge`](https://github.com/omauriciofala/SoftForge)
