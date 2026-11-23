# SoftForge — Sandbox Local de Desenvolvimento (`deploy/local/`)

Ambiente local 100% isolado e descartável construído sobre PostgreSQL 16 + `pgvector`, Redis, API FastAPI (`target: dev` com hot-reload), Worker Arq e Frontend Vite HMR, mantendo produção (`softforge-prod-*`) e staging intocados.

---

## 1. Contrato Arquitetural (`Sandbox = Postgres + Alembic`)

- **Isolamento físico:** Sem rede `traefik`, sem rede `softforge-data`, sem mount `/var/repo` e sem uso de `.env.prod`. Todas as portas são publicadas estritamente em `127.0.0.1` (`3012`, `5173`, `5432`, `6379`).
- **Schema governado pelo Alembic:** O runtime FastAPI (`apps/api/src/main.py`) exige PostgreSQL + migrações Alembic (`create_all` é proibido fora de `TESTING=1`).
- **Banco de teste dedicado (`softforge_sandbox_test`):** Ao subir o sandbox, `deploy/local/sandbox.sh up` provisiona automaticamente um segundo banco (`SANDBOX_TEST_DB=softforge_sandbox_test`) com a extensão `vector` (`pgvector`) habilitada, abortando caso `SANDBOX_TEST_DB` coincida com `POSTGRES_DB` (pois o teardown do `pytest` recria/limpa o schema de teste).

---

## 2. Comandos Principais

```bash
# Subir banco dev + banco de teste (softforge_sandbox_test), aplicar Alembic e rodar seed
bash deploy/local/sandbox.sh up

# Verificar status dos containers softforge-sandbox-*
bash deploy/local/sandbox.sh status

# Pausar containers preservando volumes do sandbox
bash deploy/local/sandbox.sh down

# Remover containers e volumes exclusivos do sandbox
bash deploy/local/sandbox.sh reset

# Reaplicar seed idempotente (admin@sandbox.local / Sandbox123!)
bash deploy/local/sandbox.sh seed
```

---

## 3. Executando Guardrails e Testes (`verify.py --test-db`)

O `tools/scripts/verify.py` aceita `--test-db {auto,postgres,sqlite}` (padrão `auto`):

1. **Veredito completo em PostgreSQL 16 + pgvector (padrão quando o sandbox está ativo):**
   ```bash
   bash deploy/local/sandbox.sh up \
     && python3 tools/scripts/verify.py --test-db postgres \
     && bash deploy/local/sandbox.sh down
   ```
2. **Loop rápido offline em SQLite (fallback explícito):**
   ```bash
   python3 tools/scripts/verify.py --test-db sqlite
   ```
   > Use apenas para feedback rápido de fatia; não exercita `ilike` UTF-8 do PostgreSQL nem busca vetorial `pgvector`.

---

## 4. Troubleshooting

- **`Postgres de teste indisponível para '--test-db postgres'`:** Execute `bash deploy/local/sandbox.sh up` antes de rodar `verify.py --test-db postgres`, ou defina `TEST_DATABASE_URL` explicitamente.
- **`SANDBOX_TEST_DB não pode ser igual a POSTGRES_DB`:** Ajuste `.env.sandbox` garantindo nomes distintos (`POSTGRES_DB=softforge_sandbox` e `SANDBOX_TEST_DB=softforge_sandbox_test`).
- **`DATABASE_URL=sqlite não é suportado em runtime`:** Em execução normal da API utilize PostgreSQL (ex.: sandbox); `TESTING=1` só deve estar ativo durante execuções de teste automatizado.
