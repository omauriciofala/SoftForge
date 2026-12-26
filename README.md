# SoftForge (`sf.redepronta.com`)

> **Framework Fullstack AI-Native, Multi-Tenant & Fábrica Modular de Sistemas**  
> *Vertical Slice Architecture • Autodiscovery Total • Design System Canônico Tabler • Docker-First*

---

## 🚀 Sobre o SoftForge

O **SoftForge** é um framework SaaS multi-tenant e fábrica de software concebido para que desenvolvedores e **Agentes Autônomos de IA (`Antigravity` & `Hermes`)** construam, evoluam e operem aplicações fullstack de missão crítica com máxima velocidade, tipagem estrita e zero acoplamento acidental.

### Pilares Arquiteturais (série `v2.x`)
- **Vertical Slice Architecture & Autodiscovery Total (*Deletion Test*):** Cada domínio agrupa contratos (`schemas.py`), modelos (`models.py`), regras (`service.py`), rotas (`router.py`), tools MCP (`mcp.py`), testes (`tests/`) no backend e módulos `meta.ts` + `*Api.ts` + `*View.tsx` (`React.lazy`) + `settings.tsx` opcional no frontend, descobertos automaticamente sem editar layouts globais.
- **Design System Canônico Tabler (`DESIGN.md` + `sf audit-design`):** Fonte única da verdade visual validada em `< 100ms` pelo CLI nativo em Rust (`tools/sf-cli`), garantindo cabeçalhos `<PageHeader />` / `<ListingHeader />`, `<ListingFilters />`, `<DataTableCard />`, `<ActionMenu />`, ícones `@tabler/icons-react` e White-Labeling por tenant.
- **Hub Único de Arquivos (`ADR-0008` — `ARQ-XXXX`):** Consolidação transversal de anexos de todos os módulos (`/arq/modulos`) com deduplicação binária `SHA-256`, miniaturas WebP e controle de privacidade (`Meus Arquivos` vs. `Compartilhados`).
- **SoftForge WhatsApp API (`ADR-0009` — `/api/wa/*`):** Motor nativo `whatsmeow` em Go (`CGO_ENABLED=0`) com persistência criptográfica Signal E2E em PostgreSQL (`schema whatsmeow`), Fan-Out Multi-Webhook assíncrono (`Arq`) e API M2M completa para múltiplos sistemas consumidores.
- **Fábrica de Projetos (`ADR-0007`):** Provisionamento de forks independentes via `create-softforge-project.sh` e poda cirúrgica de fatias + baseline de migração via `tools/scripts/prune_slices.py`.
- **Guardrails Determinísticos (`verify.py`):** Pipeline unificado validando `sf audit-design`, contrato OpenAPI 3.1, `pytest` assíncrono, migrações SQL offline, `ruff`, `mypy`, `tsc --noEmit`, `eslint --max-warnings 0` e `vitest`.

---

## 🛰️ SoftForge 2ª Geração (API Headless + Satélites)

O SoftForge atua como **backend headless** para produtos com frontend próprio. Cada satélite é uma SPA independente (repositório próprio, servida pelo Nginx) que consome a fatia correspondente em `apps/api/src/slices/<produto>` via `/api` no Traefik.

| Satélite | Fatia da API | Repositório `dev` |
| :--- | :--- | :--- |
| `carroz.redepronta.com` | `carroz` | `/var/www/dev2-carroz.redepronta.com` |
| `conversa.redepronta.com` | `conversa` | `/var/www/dev2-conversa.redepronta.com` |
| `rdo.redepronta.com` | `rdo` | `/var/www/dev2-rdo.redepronta.com` |
| `valedasmesas.com` | `legendarios` | `/var/www/dev2.valedasmesas.com` |
| `app.valedasmesas.com` | `legendarios` | `/var/www/dev2.app.valedasmesas.com` |

A fonte oficial é [`deploy/satellites.json`](deploy/satellites.json), usada pela governança de tarefas e pela promoção `/sf-atualiza-prod`. O `apps/web` mantém apenas os módulos internos da equipe SoftForge.

---

## 🧱 Estrutura do Repositório

```text
├── .agents/                    # Regras e skills especializadas da stack para Agentes de IA
├── AGENTS.md                   # Diretrizes mestras e invariantes arquiteturais
├── DESIGN.md                   # Especificação canônica do Design System (Padrão Tabler)
├── apps/
│   ├── api/                    # Backend FastAPI + Pydantic v2 + SQLAlchemy 2.0 Async + Arq + pgvector
│   └── web/                    # Frontend React 18 + TypeScript + Vite + TanStack Query v5 + Radix UI
├── services/
│   └── whatsapp-gateway/       # Microsserviço WhatsApp em Go 1.26 (whatsmeow + PostgreSQL schema)
├── deploy/                     # Compose do agy1, sandbox local e satellites.json
├── scripts/                    # Scripts nativos sf-* (sf-atualiza-prod.sh, sf-docs-release.py)
├── staging/                    # Quarentena de engenharia reversa (EXTRACTION_SPEC.md + etl_migrate.py)
├── tools/
│   ├── scripts/                # Automação (verify.py, slice_scaffold.py, prune_slices.py, dev_tasks.py)
│   └── sf-cli/                 # Auditor estático nativo em Rust (sf audit-design)
└── docker-compose.yml          # Orquestração base (PostgreSQL, Redis, API, Worker, Gateway, Web)
```

---

## ⚡ Operação Rápida

### 1. Subir Ambiente Local (Docker Compose)
```bash
cp .env.example .env
docker compose up -d --build
```
- **Aplicação Web:** `http://localhost:5173`
- **Manual do Desenvolvedor:** App `Docs` em `/developers` (produção: `https://docs.redepronta.com/developers`)
- **Especificação OpenAPI 3.1:** `http://localhost:8000/api/v1/openapi.json`
- **SoftForge WhatsApp API:** `http://localhost:8000/api/wa/instance/status`

### 2. Criar uma Nova Fatia Vertical Fullstack
```bash
python3 tools/scripts/slice_scaffold.py --name work_orders
python3 tools/scripts/migrate.py makemigrations "add work_orders"
```
Gera automaticamente a fatia Python (`apps/api/src/slices/work_orders/`) e a feature React lazy (`apps/web/src/features/work_orders/{meta.ts,workOrderApi.ts,WorkOrdersView.tsx}`) pronta para o `sf audit-design`.

### 3. Executar Guardrails e Suíte de Testes (`Postgres` × `Loop Rápido`)

O pipeline completo (`verify.py`) suporta `--test-db {auto,postgres,sqlite}` e usa **PostgreSQL 16 + pgvector** (`softforge_sandbox_test`) por padrão sempre que o sandbox local está ativo:

```bash
# Guardrail completo em PostgreSQL 16 + pgvector (recomendado antes de entregar)
bash deploy/local/sandbox.sh up \
  && python3 tools/scripts/verify.py --test-db postgres \
  && bash deploy/local/sandbox.sh down

# Loop rápido em SQLite in-memory (fallback explícito — não cobre Postgres/pgvector)
python3 tools/scripts/verify.py --test-db sqlite
```

Consulte detalhes de operação em [`deploy/local/README.md`](deploy/local/README.md).

### 4. Podar Fatias para um Novo Projeto Derivado
```bash
python3 tools/scripts/prune_slices.py --list
python3 tools/scripts/prune_slices.py --minimal --dry-run
```

---

## 📜 Licença
Distribuído sob a licença [MIT](LICENSE).  
Repositório Oficial: **`https://github.com/omauriciofala/SoftForge`** (`git@github.com:omauriciofala/SoftForge.git`)
