# Getting Started Guide (Quickstart)

> **SoftForge v1.0+** — AI-Native Fullstack Framework & Multi-App Modular Platform  
> *From zero to your first auto-discovered vertical slice, audited in Rust and MCP-enabled in minutes.*

---

## 1. Overview & Prerequisites

**SoftForge** is an **AI-Native** Fullstack ecosystem built on **Vertical Slice Architecture**, designed to be operated seamlessly by human engineers and autonomous AI agents (**Antigravity CLI (`agy`)** and **Hermes Agent**).

Prerequisites:
- **Python 3.12+** (FastAPI, SQLAlchemy 2.0 Async, Pydantic v2, Alembic)
- **Node.js 20+** (React 18, Vite, TypeScript, Tailwind CSS, TanStack Query, `@xterm/xterm`)
- **PostgreSQL 16 + `pgvector`** (Docker staging/production) or **in-memory SQLite** (instant test execution)
- **Rust CLI (`sf`)**: native binary at `tools/sf-cli/target/release/sf` for `< 5ms` static Design System and slice auditing

---

## 2. Creating Your First Auto-Discovered Vertical Slice

In SoftForge, **you never need to manually edit central router files**. Both backend slices and frontend views are auto-discovered:

```bash
python3 tools/scripts/slice_scaffold.py --name contracts
```

This generates `apps/api/src/slices/contracts/` with `models.py`, `schemas.py`, `service.py`, `router.py`, optional `mcp.py`, and `tests/test_contracts_slice.py`. On the frontend, declare `FEATURE_META` in `apps/web/src/features/<slice>/meta.ts` (synchronous sidebar metadata) and re-export it in `*View.tsx` (auto-discovered and lazy-loaded via `React.lazy` in `registry.tsx`).

Run the unified verification pipeline before committing:
```bash
./tools/sf-cli/target/release/sf audit-design
python3 tools/scripts/verify.py
```

`verify.py` automatically runs the Rust static design audit (`sf audit-design`), syncs the `/docs/*` documentation portal (`sync_docs_portal.py`), exports the OpenAPI 3.1 schema (`export_openapi.py`), validates Alembic migrations, and runs `pytest`, `ruff`, `tsc`, `eslint`, and `vitest`.
