# Especificação de Extração Funcional, Domínio e ETL de Migração
> **Sistema de Origem:** `{SYSTEM_NAME}`  
> **Status:** `Em Análise` | `Em Desenvolvimento` | `ETL Homologado` | `Migrado`  
> **Fatia Vertical de Destino no SoftForge:** `apps/api/src/slices/{TARGET_SLICE}/`  
> **Feature Frontend no SoftForge:** `apps/web/src/features/{TARGET_SLICE}/`  

---

## 1. Identificação do Sistema Legado

- **Nome do Projeto/Módulo:** `{SYSTEM_NAME}`
- **Origem / Repositório Original:** (ex: `/var/www/<dominio>` ou `git@github.com:omauriciofala/...`)
- **Stack Original do Legado:** (ex: PHP/Laravel + MariaDB, Flask/Python + SQLite, Express + MySQL)
- **Acervo de Arquivos Legado (`/var/repo/`):** (ex: `/var/repo/<dominio>/`)
- **Framework de UI Original:** (ex: Bootstrap, Blade, jQuery) — *Lembrete: Nenhum elemento de UI antigo será reaproveitado no SoftForge*.
- **Data de Início da Análise:** `YYYY-MM-DD`

---

## 2. Glossário de Domínio (Linguagem Ubíqua — Skill `domain-modeling`)

Defina os conceitos de negócio extraídos do sistema original (sem jargão de tabelas antigas), suas invariantes e os sinônimos ambíguos que devem ser evitados. Este bloco alimenta o `Glossario.md` em `5. Agêntico/Projetos/<dominio>/`:

| Termo Canônico | Definição de Negócio e Invariantes | Sinônimos Rejeitados |
| :--- | :--- | :--- |
| **Exemplo** | Registro oficial de... Pertence sempre a um Workspace. | *Item Solto*, *Ficha Antiga* |

---

## 3. Escopo Funcional & Decisões Arquiteturais

### O que SERÁ migrado para o SoftForge:
- [ ] Regra 1: ...
- [ ] Regra 2: ...

### O que NÃO será migrado (Descarte / Otimização):
- [ ] Módulo legado obsoleto: ...
- [ ] Gambiarras ou regras descontinuadas: ...

---

## 4. Matriz de De-Para de Dados e ETL (`etl_migrate.py`)

Mapeamento das entidades originais para modelos SQLAlchemy 2.0 do SoftForge (herdeiros de `src.core.database.Base`) e regras de conversão determinística de chaves (`legacy_id -> uuid5(NAMESPACE, "entidade:id")`).

| Tabela Legada | Tabela SoftForge (`models.py`) | Chave Antiga → UUIDv5 | Campos Principais | Vínculo `/var/repo/` (`stored_files`) |
| :--- | :--- | :--- | :--- | :--- |
| `tb_exemplo` | `{TARGET_SLICE}_items` | `id (INT)` → `uuid5("{TARGET_SLICE}:id")` | `id`, `workspace_id`, `name`, `status` | `anexo_path` → `entity_type="{TARGET_SLICE}"` |

### Estrutura Detalhada dos Campos (`models.py`):
```python
class Exemplo(Base):
    __tablename__ = "{TARGET_SLICE}_items"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # Demais campos mapeados...
```

---

## 5. Matriz de Contratos & Endpoints da API

Mapeamento das rotas antigas para contratos Pydantic v2 e endpoints FastAPI.

| Endpoint Original | Método | Rota SoftForge | Schemas (Input / Output) | Papel Mínimo (RBAC) |
| :--- | :--- | :--- | :--- | :--- |
| `/api/items` | `GET` | `/workspaces/{workspace_id}/{TARGET_SLICE}` | `None` / `list[ItemResponse]` | `VIEWER` |
| `/api/items` | `POST` | `/workspaces/{workspace_id}/{TARGET_SLICE}` | `ItemCreate` / `ItemResponse` | `MEMBER` |
| `/api/items/:id` | `GET` | `/workspaces/{workspace_id}/{TARGET_SLICE}/{id}` | `None` / `ItemResponse` | `VIEWER` |
| `/api/items/:id` | `PATCH`| `/workspaces/{workspace_id}/{TARGET_SLICE}/{id}` | `ItemUpdate` / `ItemResponse` | `MEMBER` |
| `/api/items/:id` | `DELETE`| `/workspaces/{workspace_id}/{TARGET_SLICE}/{id}` | `None` / `204 No Content` | `ADMIN` |

---

## 6. Regras de Negócio e Algoritmos (`service.py`)

1. **Validação de Entrada:**
   - Regra: ...
2. **Cálculos ou Processamento:**
   - Regra: ...
3. **Efeitos Colaterais / Notificações / Auditoria:**
   - Disparo de evento de auditoria (`src.slices.audit.service.log_audit_event`): ...
   - Notificação in-app (`src.slices.notifications.service.create_notification`): ...

---

## 7. Jornada do Usuário & Interface (Design System SoftForge)

> ⚠️ **ATENÇÃO:** NUNCA copie HTML, CSS, Bootstrap, Materialize ou arquivos de estilo do sistema legado.  
> A UI no SoftForge deve ser 100% nativa em React + Tailwind CSS + componentes de `@/components/ui/` + ícones `@tabler/icons-react` (ou `lucide-react`).

### Telas a Criar em `apps/web/src/features/{TARGET_SLICE}/`:
- [ ] **Visão Principal (`{TARGET_SLICE_PASCAL}View.tsx`):**
  - Descoberta automaticamente pelo `apps/web/src/features/registry.tsx`.
  - Componentes SoftForge: `Card`, `Badge`, `Button`, `Input`, `EntityAttachments`.

---

## 8. Critérios de Aceite, Testes e Homologação de ETL

Testes de integração em `apps/api/src/slices/{TARGET_SLICE}/tests/test_{TARGET_SLICE}_slice.py`:
- [ ] `test_{TARGET_SLICE}_crud_lifecycle`: Criação, leitura, atualização e exclusão completa.
- [ ] `test_{TARGET_SLICE}_multi_tenant_isolation`: Garantir que Workspace A não enxerga dados de Workspace B.
- [ ] `test_{TARGET_SLICE}_rbac_permissions`: Membros com papel VIEWER não conseguem deletar ou criar.
- [ ] `test_{TARGET_SLICE}_validation_rules`: Rejeição com status 422 para payloads inválidos.

Homologação de ETL (`staging/{SYSTEM_NAME}/etl_migrate.py`):
- [ ] `python staging/{SYSTEM_NAME}/etl_migrate.py --dry-run` executado sem erros de integridade.
- [ ] Contagem de registros migrados e vínculo de anexos em `/var/repo/` conferidos em `dev-*`.

---

## 9. Checklist de Validação Final

- [ ] Fatia vertical gerada via `python tools/scripts/slice_scaffold.py --name {TARGET_SLICE}`.
- [ ] Auditoria de conformidade aprovada: `python tools/scripts/reverse_engineering.py audit --slice {TARGET_SLICE}`.
- [ ] Contratos exportados: `python tools/scripts/export_openapi.py`.
- [ ] Testes e guardrails 100% aprovados: `python tools/scripts/verify.py`.
- [ ] Documentação atualizada em `docs/pt-br/` e `Glossario.md` sincronizado no Obsidian (`5. Agêntico/Projetos/<dominio>/`).
