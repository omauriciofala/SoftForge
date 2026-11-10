---
name: api-security-best-practices
description: "Padrões de segurança de API do SoftForge (FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Vertical Slices): autenticação JWT via src/core/security.py, RBAC multi-tenant via require_workspace_role, validação de schema Pydantic, rate limiting via src/core/ratelimit e headers defensivos do middleware. Use ao criar ou proteger endpoints, conduzir auditoria de segurança ou revisar conformidade OWASP API Top 10 na stack FastAPI."
risk: safe
source: community-adapted-softforge
date_added: "2026-10-11"
---

# API Security Best Practices — SoftForge (FastAPI + Pydantic v2)

Guia de segurança de API **adaptado ao ecossistema SoftForge** (FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Vertical Slices). O SoftForge **já entrega** os pilares de segurança via módulos canônicos do core — esta skill ensina a **usá-los corretamente** nas fatias verticais.

> **Regra de ouro:** nunca implemente auth, RBAC, validação ou rate limiting "na mão" quando o SoftForge já expõe a abstração canônica. Reuse os módulos abaixo — duplicar lógica de segurança cria divergência e superfície de ataque.

---

## 1. Autenticação — JWT via `src/core/security.py`

A camada de auth é centralizada e já pronta (`src/core/security.py`). **Importe do core**, nunca reescreva JWT na fatia:

```python
from src.core.security import create_access_token, create_refresh_token, decode_token
from src.core.security import get_password_hash, verify_password
```

- `get_password_hash` / `verify_password` — **bcrypt** com salt embutido. Nunca armazene senha em texto puro nem use hash fraco.
- `create_access_token(data, expires_delta=None)` / `create_refresh_token(...)` — JWTs assinados com `settings.SECRET_KEY`; expiração padrão `settings.ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS`; claims `exp`, `type` e `jti` (identificador único viabiliza revogação/blacklist).
- `decode_token(token)` — valida assinatura/algoritmo/expiração.

Dependências por fatia (aponte para `src.slices.*.dependencies`):
- `get_current_user` (`src.slices.auth.dependencies`) — resolve o `User` autenticado a partir do `Authorization: Bearer`.
- `get_current_api_key` (`src.slices.apikeys.dependencies`) — resolve acesso M2M por API Key.

**Uso canônico em rota:**

```python
from typing import Annotated
from fastapi import Depends
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User

@router.get("/profile")
async def profile(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    return current_user
```

Anti-padrões:
- ❌ Implementar JWT próprio na fatia (duplicação da assinatura/expiração canônica).
- ❌ Colocar dados sensíveis (senha, hash) no payload do JWT — token **não** é criptografado.
- ❌ Retornar `password_hash` ao cliente; use `response_model`/`.model_validate()` para filtrar o DTO.

---

## 2. Autorização — RBAC + Multi-Tenancy via `require_workspace_role`

Todo recurso de negócio pertence a um `workspace_id`; o SoftForge valida **membresia + papel mínimo** com uma dependência pronta (`src.slices.workspaces.dependencies`):

```python
from typing import Annotated
import uuid
from fastapi import Depends, Path
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceRole, WorkspaceMember

@router.get("/workspaces/{workspace_id}/items")
async def list_items(
    workspace_id: Annotated[uuid.UUID, Path()],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
):
    # Garantido: usuário é membro do workspace E tem papel >= VIEWER
    ...
```

`require_workspace_role(min_role: WorkspaceRole = WorkspaceRole.VIEWER)`:
- **Blinda o tenant:** verifica que o usuário é `WorkspaceMember` daquele `workspace_id` (403 = não-membro).
- **Valida papel mínimo:** compara via `ROLE_HIERARCHY` (`VIEWER < OPERATOR < ADMIN`, etc.) — 403 com mensagem do papel exigido vs atual.
- **M2M:** se for API Key, exige `api_key.workspace_id == workspace_id` (isolamento de tenant por chave).

Anti-padrões:
- ❌ Filtrar por `workspace_id` apenas na query sem a dependência (vaza dados entre tenants).
- ❌ Confiar só em `get_current_user` numa rota que deveria ter RBAC (Broken Object/Function Level Authorization).
- ❌ Escolher papel mínimo frouxo (ex.: `VIEWER` para exclusão) — eleve para `ADMIN`/`OPERATOR` conforme a operação.

---

## 3. Validação de Input — Pydantic v2 (`schemas.py`)

O contrato público de cada fatia vive em `schemas.py` (DTOs Pydantic v2). O FastAPI valida automaticamente e devolve **422** — não escreva validação manual de campos:

```python
from pydantic import BaseModel, EmailStr, Field, field_validator

class CreateUser(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    workspace_name: str = Field(min_length=2, max_length=100)

    @field_validator("password")
    @classmethod
    def _senha_forte(cls, v: str) -> str:
        if not any(c.isupper() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("A senha deve conter letra maiúscula e número")
        return v
```

Anti-padrões:
- ❌ Concatenar SQL (injeção) — use sempre SQLAlchemy com binds/parâmetros.
- ❌ Fazer parse manual de input no service quando há schema Pydantic.
- ❌ Vazar detalhes de implementação em erros (traceback, nome interno de tabela/coluna).
- ❌ Sanitizar HTML com regex próprio — use biblioteca adequada; nunca confie em blacklist.

---

## 4. Rate Limiting — `src/core/ratelimit`

O SoftForge tem limiter próprio (`src.core.ratelimit`) com **Sliding Window** e dois backends transparentes: **Memory** (testes/dev: `TESTING=true` ou `ENVIRONMENT=development`) e **Redis** (produção), com fallback automático. Use a fábrica de dependência:

```python
from fastapi import Depends
from src.core.ratelimit.dependencies import check_rate_limit

@router.post("/auth/login")
async def login(
    _rl: None = Depends(check_rate_limit(requests=5, window_seconds=300, by="ip", action="login")),
):
    ...
```

`check_rate_limit(requests=60, window_seconds=60, by="auto", action="default")`:
- `by`: `"ip"`, `"user"`, `"api_key"` ou `"auto"` (prioriza api_key → user → ip).
- Injeta cabeçalhos RFC `X-RateLimit-Limit/Remaining/Reset`; ao estourar lança `RateLimitExceededException` (**HTTP 429** + `Retry-After`).

Onde priorizar limites mais estritos:
- `auth/login` e `auth/register` → poucas tentativas por IP (anti brute-force).
- Operações pesadas / análise / upload → cota menor.
- Demais rotas → limite genérico (ex.: 60/min).

Anti-padrões:
- ❌ Implementar limiter próprio (contador em dicionário sem expiração) — use `check_rate_limit`.
- ❌ Aplicar o mesmo limite em `login` e em rotas normais (brute-force fica livre).

---

## 5. Headers defensivos — já aplicados pelo middleware

`src.core.middleware.SecurityHeadersMiddleware` já injeta em **todas** as respostas:
- `X-Content-Type-Options: nosniff` (MIME-sniffing)
- `X-Frame-Options: DENY` (clickjacking)
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: geolocation=(), camera=(), microphone=()`

Não duplique esses headers por rota. Configure o **CORS** na config global — libere apenas origens de confiança (nunca `"*"` com credenciais).

---

## 6. Checklist de Segurança de Rota (mapeado ao OWASP API Top 10)

- [ ] **Autenticação (Broken Auth):** rota protegida usa `Depends(get_current_user)` / `get_current_api_key` quando não é pública.
- [ ] **Autorização (BOLA/BFLA):** rota com `workspace_id` usa `require_workspace_role(...)` com o papel mínimo correto.
- [ ] **Propriedade (BOPLA):** não retorna `password_hash`/campos sensíveis; `response_model` filtra o DTO.
- [ ] **Validação (injeção/XSS):** payload modelado em `schemas.py` (Pydantic v2); sem concatenação de SQL; erros genéricos ao cliente.
- [ ] **Rate limiting (consumo de recursos):** `check_rate_limit` com limite adequado (estrito em auth, genérico no resto).
- [ ] **Headers (misconfig):** confirmado que a resposta carrega os 4 headers via middleware.
- [ ] **Segredos:** nenhum `SECRET_KEY` hardcoded; tudo via `settings`/env (`src.config.settings`).
- [ ] **Testes:** rota coberta com cenários negativos (401/403/422/429) na suíte da fatia + `python tools/scripts/verify.py`.

---

## 7. Referência conceitual (design)

Para padrões de *desenho* de segurança além desta stack, consulte o **OWASP API Security Top 10** (https://owasp.org/www-project-api-security/) e o **RFC 8725** (JWT). A adaptação aqui presente (FastAPI/Pydantic, módulos do core) é o que deve guiar qualquer código no SoftForge.

## Related Skills
- `@pytest-skill` — escrever os testes de cenários 401/403/422/429 da fatia
- `@code-review` — revisar conformidade de segurança antes de entregar
- `@systematic-debugging` — investigar falha de autorização/rate limit sem chutar