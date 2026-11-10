---
name: postgres-best-practices
description: "Diretrizes de banco de dados do SoftForge (SQLAlchemy 2.0 + Alembic): modelos tipados com Mapped/mapped_column + Uuid herdando de src.core.database.Base, índices em Foreign Keys, prevenção de N+1 (selectinload/joinedload), migrações seguras e compatibilidade SQLite (testes) vs PostgreSQL (produção). Use ao modelar tabelas, escrever consultas ou criar migrações na stack Python/FastAPI."
risk: safe
source: community-adapted-softforge
date_added: "2026-10-11"
---

# PostgreSQL & SQLAlchemy Best Practices (SoftForge)

Guia de engenharia de banco relacional **adaptado ao SoftForge** (SQLAlchemy 2.0 assíncrono + Alembic + Pydantic). O `AGENTS.md` e as `rules/` genéricas da Supabase tratam de RLS, connection pooling e tuning de infra **que não se aplicam** ao SoftForge: o multi-tenancy aqui é por `workspace_id` na aplicação (não RLS de banco), e o pool é gerenciado pelo `create_async_engine` do core. O que rege o código é o padrão abaixo.

> **Regra de ouro:** use sempre o `Base` do `src.core.database`, os tipos do SQLAlchemy 2.0 tipado (`Mapped`/`mapped_column`) e o `Uuid` — nunca volte para o estilo `Column(...)` antigo.

---

## 1. Princípios Inegociáveis

1. **Herdar de `src.core.database.Base`.** Todo modelo em `apps/api/src/slices/<fatia>/models.py` estende o `Base`, que **já fornece** `id` (`Uuid(as_uuid=True)`, PK, index), `created_at` e `updated_at` (UTC). **Não redeclare** esses três campos.
2. **Separação rígida DTO × ORM:** `models.py` é persistência; `schemas.py` (Pydantic v2) é o contrato público. Nunca devolva um modelo ORM direto à API sem `response_model`/`.model_validate()`.
3. **Compatibilidade dupla:** 100% dos testes rodam em SQLite (`sqlite+aiosqlite:///:memory:`), e o mesmo código precisa rodar em PostgreSQL em produção — use tipos agnósticos (abaixo).
4. **Frame de sessão:** a sessão assíncrona vem de `get_db()` (`src.core.database`); o `engine` usa `pool_pre_ping=True`.

---

## 2. Padrão real de modelo (SQLAlchemy 2.0 tipado)

Referência fiel — veja `src/slices/workspaces/models.py`:

```python
import uuid
from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from src.core.database import Base

class StoredFile(Base):
    __tablename__ = "stored_files"

    # NÃO redeclarar id/created_at/updated_at — vêm do Base (Uuid PK + timestamps)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True, nullable=False,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
        index=True, nullable=False,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
```

Regras do padrão:
- **UUID como `Uuid(as_uuid=True)`** com `default=uuid.uuid4` (via Base) — indexável em B-Tree, idêntico em SQLite e Postgres.
- **`Mapped[type]` + `mapped_column(...)`** (não `Column`). Tipos `Mapped[str | None]` para colunas opcionais.
- **Enums com `native_enum=False`** `String` guardado (compatível SQLite/Postgres; **não** use `Enum(..., native_enum=True)` que SQLite não suporta).
- **JSON com `sqlalchemy.JSON`** (vira `json` no SQLite e `json/jsonb` no Postgres).
- **Datas UTC com `DateTime(timezone=True)`.**
- **Convenção de nomenclatura** já definida no `Base` (`POSTGRES_NAMING_CONVENTION`) — constraints/Alembic geram nomes estáveis (`fk_...`, `ix_...`).

---

## 3. Índices

1. **Toda Foreign Key declara `index=True`** (`workspace_id`, `user_id`, ...) — evita full table scan em joins/cascade.
2. **Índices compostos** para filtros combinados — em `__table_args__`:
```python
from sqlalchemy import Index
class StoredFile(Base):
    ...
    __table_args__ = (
        Index("ix_stored_files_ws_public", "workspace_id", "is_public"),
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member"),
    )
```
3. **Índices parciais (Postgres)** quando só uma fração é consultada com frequência:
```python
Index("ix_pending_invites", WorkspaceInvite.workspace_id,
      postgresql_where=(WorkspaceInvite.status == "pending"))
```

---

## 4. Prevenção de N+1 (Eager Loading)

Nunca itere sobre relacionamentos dentro de loop sem pré-carregar:
```python
from sqlalchemy import select
from sqlalchemy.orm import selectinload, joinedload

# 1-para-muitos / muitos-para-muitos → selectinload
stmt = select(Workspace).where(Workspace.id == workspace_id).options(
    selectinload(Workspace.members))
workspace = (await session.scalars(stmt)).first()

# muitos-para-um (FK) → joinedload
stmt = select(DevTask).where(DevTask.workspace_id == workspace_id).options(
    joinedload(DevTask.creator))
tasks = (await session.scalars(stmt)).all()
```

---

## 5. Migrações seguras com Alembic

1. **Geração e validação no guardrail:**
   ```bash
   make migrate            # = docker compose exec api alembic upgrade heads
   python tools/scripts/verify.py   # valida migrate.py sql (gera SQL sem aplicar)
   ```
2. **Índice em tabela volumosa (só Postgres) sem lock:** `postgresql_concurrently=True`.
3. **Default não-bloqueante em `NOT NULL` nova:** use constante (`server_default="false"` / `"0"`); o Postgres aplica em metadados sem reescrever a tabela.
4. **Sempre implemente `downgrade()`** (reversível).

---

## 6. Tipos de dados agnósticos (SQLite dev ⇄ Postgres prod)

| Caso | Tipo |
|---|---|
| Chave primária / FK | `Uuid(as_uuid=True)` com `uuid.uuid4` |
| Json estruturado | `sqlalchemy.JSON` |
| Datas | `DateTime(timezone=True)` (UTC) |
| Texto com limite | `String(n)` |
| Enumerado | `Enum(..., native_enum=False)` (armazena `String`) |
| Booleano | `Boolean` |

**Sofora literalmente em SQLite e em Postgres:** evite tipos Postgres-only na definição (`ARRAY`, `JSONB`, `TSVECTOR`, `BYTEA`) quando o dado precisa de teste em SQLite — use `JSON`/`String` compatíveis. Se produção exigir um recurso Postgres-only (ex.: full-text `tsvector`), faça a particularidade num **migration separate** Postgres-guarded, não no modelo compartilhado.

---

## 7. Checklist de Modelagem e Banco

- [ ] Modelo herda de `Base` — sem redeclarar `id`/`created_at`/`updated_at`.
- [ ] Usa `Mapped`/`mapped_column` + `Uuid`, **não** `Column(String(32))`.
- [ ] Enums usam `native_enum=False`; JSON usa `sqlalchemy.JSON`; datas UTC.
- [ ] Toda Foreign Key tem `index=True`; composições em `__table_args__`.
- [ ] Consultas com relacionamento usam `selectinload`/`joinedload` (sem N+1).
- [ ] Migração reversível (`downgrade()`), defaults `server_default` quando `NOT NULL` nova.
- [ ] `make migrate` + `python tools/scripts/verify.py` passam.

---

## 8. Note sobre as regras Supabase (AGENTS.md + rules/)

O restante deste pacote (AGENTS.md, `rules/`) documenta Postgres genérico (RLS, pooling, VACUUM, `pg_stat_statements`, advisory locks). **Algumas não se aplicam ao SoftForge:** RLS (multi-tenancy é por `workspace_id` na aplicação, não por política de banco) e connection pooling de MLI (o core usa pool do `create_async_engine` com `pool_pre_ping`). Onde **aplicar** (índices, N+1, default não-bloqueante, ids) está coberto nas seções 1–6 acima — use-as como a fonte para o código SoftForge.