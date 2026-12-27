# Contratos & OpenAPI 3.1

> **Sincronização Tipada de Ponta a Ponta (`ADR-0007`)**  
> *FastAPI, Pydantic v2, Módulos `*Api.ts` sobre `@/lib/api-client` e TanStack Query v5.*

---

## 1. Fonte Única da Verdade

No SoftForge, toda a comunicação entre Backend e Frontend parte do contrato **OpenAPI 3.1.0** gerado automaticamente pelos schemas Pydantic v2 (`schemas.py`) de cada fatia vertical.

---

## 2. Extração Estática a Frio (`export_openapi.py`)

O script `tools/scripts/export_openapi.py` extrai a especificação completa **a frio** (ou delega automaticamente ao container `softforge-sandbox-api`):
```bash
python3 tools/scripts/export_openapi.py
```
Isso gera o contrato canônico `apps/api/openapi.json`.

---

## 3. Clientes HTTP Tipados por Fatia (`*Api.ts` + TanStack Query v5)

Conforme o `ADR-0007`, cada fatia vertical no frontend (`apps/web/src/features/<fatia>/`) declara seu próprio módulo cliente coeso `<fatia>Api.ts` sobre `AXIOS_INSTANCE` (`@/lib/api-client`):

- **DTOs TypeScript explícitos** espelhando `schemas.py` / `openapi.json`.
- **Hooks do TanStack Query v5** (`useQuery`, `useMutation`) sempre incluindo `workspaceId` na `queryKey` para isolamento multi-tenant.
- **Cliente Axios Central (`apps/web/src/lib/api-client.ts`)** com renovação silenciosa de JWT (`refresh_token` + cookies `HttpOnly`) e injeção automática de `Authorization: Bearer`.
- **Zero codegen bloqueante:** `npm run dev` e `npm run build` iniciam diretamente o Vite e o `tsc`, mantendo os repositórios e forks leves.

---

## 4. Política de Git & Qualidade Contínua

- **Validação no Pipeline (`verify.py`):** O script `tools/scripts/verify.py` exporta o `openapi.json`, roda os testes das fatias e executa `npm run typecheck` + `npm run lint` + `npm test`, garantindo integridade de tipos antes de qualquer entrega.

---

## 5. Exposição Pública Viva (`/developers`, Scalar & LLMs)

Além do arquivo versionado localmente, a API publica o contrato OpenAPI 3.1 em tempo real no domínio da instalação (ex.: `https://docs.exemplo.com`):
- **Referência Interativa (Scalar):** `/developers/referencia` — exploração interativa de rotas e schemas no navegador.
- **Contrato JSON ao Vivo:** `GET /developers/openapi.json`
- **Contrato YAML ao Vivo:** `GET /developers/openapi.yaml`
- **Descoberta para IAs & Agentes:** `GET /llms.txt` (índice das páginas públicas publicadas) e `GET /llms-full.txt` (corpus Markdown completo).
