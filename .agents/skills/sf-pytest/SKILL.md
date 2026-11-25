---
name: sf-pytest
description: "Padrão oficial de testes automatizados para o SoftForge: testes assíncronos de Vertical Slices com httpx.AsyncClient, fixtures de autenticação JWT, validação de RBAC/multi-tenancy por workspace_id e integração com verify.py."
---

# Testes de Fatias FastAPI com Pytest (`sf-pytest`)

Guia oficial de testes automatizados para as fatias verticais do SoftForge em `apps/api/src/slices/<feature>/tests/test_<feature>_slice.py`.

---

## 1. Princípios Inegociáveis

1. **Testes Obrigatórios por Fatia:** Toda fatia ou rota em `apps/api/src/slices/<feature>/` deve conter testes de integração em `tests/test_<feature>_slice.py` executados preferencialmente contra PostgreSQL 16 + `pgvector` no sandbox (`deploy/local/sandbox.sh up`), com fallback rápido em SQLite in-memory (`sqlite+aiosqlite:///:memory:`).
2. **Nenhuma Alteração sem 100% de Aprovação:** Valide a suíte antes de declarar conclusão via `python3 tools/scripts/verify.py`.
3. **Testes Ponta-a-Ponta na Fronteira HTTP (*Seam*):** Exercite as rotas reais com `httpx.AsyncClient` (fixture `client: AsyncClient`), validando contratos Pydantic v2, persistência SQLAlchemy 2.0 e RBAC multi-tenant (`workspace_id`).

---

## 2. Estrutura Padrão de Teste de Fatia Multi-Tenant

```python
import uuid
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_feature_lifecycle_and_rbac(client: AsyncClient) -> None:
    """Valida autenticação, criação de workspace, operação da fatia e RBAC."""
    email = f"user_{uuid.uuid4().hex[:6]}@example.com"
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Test User"},
    )
    assert reg_res.status_code == 201

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Teste", "slug": f"ws-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    create_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Projeto A", "description": "Escopo inicial"},
        headers=headers,
    )
    assert create_res.status_code == 201
```

---

## 3. Isolamento Multi-Tenant (`403 Forbidden`)

Sempre teste que um usuário autenticado fora do `workspace_id` recebe `403`:

```python
@pytest.mark.asyncio
async def test_tenant_isolation_forbidden(client: AsyncClient) -> None:
    # Usuário A cria workspace_a; Usuário B tenta acessar /api/v1/workspaces/{workspace_a}/...
    forbidden_res = await client.get(
        f"/api/v1/workspaces/{workspace_a_id}/projects",
        headers=headers_b,
    )
    assert forbidden_res.status_code == 403
```

---

## 4. Como Executar os Testes (Servidor `agy1` e Ambientes Locais)

```bash
# Testar uma fatia específica rapidamente no sandbox Postgres:
docker exec -w /app softforge-sandbox-api pytest src/slices/suprimentos/tests/ -q

# Testar todas as fatias da API no sandbox:
docker exec -w /app softforge-sandbox-api pytest -q

# Pipeline unificado de guardrails no host (usa Postgres sandbox em auto ou --test-db sqlite):
python3 tools/scripts/verify.py
```

---

## 5. Checklist de Qualidade

- [ ] Usa `httpx.AsyncClient` (`client: AsyncClient`) — nunca `starlette.testclient.TestClient` síncrono legado?
- [ ] Gera e-mails e slugs únicos (`uuid.uuid4().hex`) sem depender de ordem de execução?
- [ ] Cobre cenários felizes (`200`/`201`) e negativos (`400`/`401`/`403`/`422`)?
- [ ] `python3 tools/scripts/verify.py` passa com 100% de sucesso?
