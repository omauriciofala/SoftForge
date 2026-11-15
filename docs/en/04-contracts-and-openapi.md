# Contracts & OpenAPI 3.1

> **End-to-End Type Safety (`ADR-0007`)**  
> *FastAPI, Pydantic v2, Per-Slice `*Api.ts` Modules over `@/lib/api-client`, and TanStack Query v5.*

---

## 1. Universal Source of Truth

All network contracts derive from the **OpenAPI 3.1.0** specification exported from backend Pydantic v2 schemas (`schemas.py`) inside each vertical slice.

---

## 2. Cold Static Extraction (`export_openapi.py`)

The script `tools/scripts/export_openapi.py` statically exports the OpenAPI 3.1 contract (or delegates transparently to `softforge-dev-api` on the `agy1` host):
```bash
python3 tools/scripts/export_openapi.py
```
This updates `apps/api/openapi.json` deterministically.

---

## 3. Typed Per-Slice HTTP Clients (`*Api.ts` + TanStack Query v5)

Per `ADR-0007`, each frontend feature (`apps/web/src/features/<slice>/`) defines a cohesive `<slice>Api.ts` module built on `AXIOS_INSTANCE` (`@/lib/api-client`):

- **Explicit TypeScript DTOs** mirroring `schemas.py` / `openapi.json`.
- **TanStack Query v5 Hooks** (`useQuery`, `useMutation`) always scoping `queryKey` by `workspaceId`.
- **Configured Axios Client (`apps/web/src/lib/api-client.ts`)** with silent JWT refresh (`refresh_token` + `HttpOnly` cookies) and Bearer token injection.
- **Zero CodeGen Bloat:** `npm run dev` and `npm run build` run Vite and `tsc` directly without generating thousands of unused files.

---

## 4. Git Policy & Quality Assurance

- **Gatekeeper Validation (`verify.py`):** `tools/scripts/verify.py` exports `openapi.json`, runs backend integration tests, and executes `npm run typecheck`, `npm run lint`, and `npm test` before any delivery.
