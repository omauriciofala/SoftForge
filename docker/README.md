# Docker do SoftForge

Tudo o que é Docker fica nesta pasta: as duas stacks, o comando e esta documentação.

| Arquivo | Para que serve |
| :--- | :--- |
| [`compose.dev.yml`](compose.dev.yml) | **Desenvolvimento.** Sobe pronto, só neste computador |
| [`compose.prod.yml`](compose.prod.yml) | **Produção** em uma VPS própria |
| [`dev.sh`](dev.sh) | Liga, desliga e recria o desenvolvimento |

Cada stack é completa em um arquivo só. Os `Dockerfile` continuam ao lado do código que montam (`apps/api`, `apps/web`, `services/whatsapp-gateway`).

> **Ainda fora daqui:** o `docker-compose.yml` da raiz e o `deploy/agy1/` atendem a publicação atual do servidor `agy1`. Não use para desenvolver nem para instalar.

## Desenvolvimento

```bash
bash docker/dev.sh up
```

Abra `http://localhost:5173`. No menu de três pontos da tela de login, escolha o usuário de teste e entre **sem senha**:

| Papel | E-mail |
| :--- | :--- |
| Dono | `dono@example.com` |
| Administrador | `administrador@example.com` |
| Membro | `membro@example.com` |
| Leitor | `leitor@example.com` |

Para testar o login comum, use um desses e-mails com a senha `Sandbox123!`.

### A flag `SOFTFORGE_STACK`

É ela que identifica o desenvolvimento e libera a entrada sem senha. O valor fica escrito em `compose.dev.yml`, e nunca em `.env`.

- **Sem a flag:** o menu não aparece e as rotas `/api/v1/auth/dev/*` respondem 404.
- **Com a flag e `ENVIRONMENT` diferente de `development`, ou com o banco `softforge_db`:** a API se recusa a ligar.
- **Os usuários de teste** são criados só pelo seed, que não roda sem a flag.

## Produção

```bash
cp .env.prod.example .env.prod && chmod 600 .env.prod   # preencha os segredos
docker compose --env-file .env.prod -f docker/compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker/compose.prod.yml run --rm api alembic upgrade heads
```

---

# Detalhes do desenvolvimento

## 1. Contrato Arquitetural (`Sandbox = Postgres + Alembic`)

- **Isolamento físico:** Sem rede `traefik`, sem rede `softforge-data`, sem mount `/var/repo` e sem uso de `.env.prod`. Todas as portas são publicadas estritamente em `127.0.0.1` (`3012`, `5173`, `5432`, `6379`).
- **Schema governado pelo Alembic:** O runtime FastAPI (`apps/api/src/main.py`) exige PostgreSQL + migrações Alembic (`create_all` é proibido fora de `TESTING=1`).
- **Banco de teste dedicado (`softforge_sandbox_test`):** Ao subir o sandbox, `docker/dev.sh up` provisiona automaticamente um segundo banco (`SANDBOX_TEST_DB=softforge_sandbox_test`) com a extensão `vector` (`pgvector`) habilitada, abortando caso `SANDBOX_TEST_DB` coincida com `POSTGRES_DB` (pois o teardown do `pytest` recria/limpa o schema de teste).

---

## 2. Comandos Principais

```bash
# Subir banco dev + banco de teste (softforge_sandbox_test), aplicar Alembic e rodar seed
bash docker/dev.sh up

# Verificar status dos containers softforge-sandbox-*
bash docker/dev.sh status

# Pausar containers preservando volumes do sandbox
bash docker/dev.sh down

# Remover containers e volumes exclusivos do sandbox
bash docker/dev.sh reset

# Reaplicar seed idempotente (usuários de teste)
bash docker/dev.sh seed
```

---

## 3. Executando Guardrails e Testes (`verify.py --test-db`)

O `tools/scripts/verify.py` aceita `--test-db {auto,postgres,sqlite}` (padrão `auto`):

1. **Veredito completo em PostgreSQL 16 + pgvector (padrão quando o sandbox está ativo):**
   ```bash
   bash docker/dev.sh up \
     && python3 tools/scripts/verify.py --test-db postgres \
     && bash docker/dev.sh down
   ```
2. **Loop rápido offline em SQLite (fallback explícito):**
   ```bash
   python3 tools/scripts/verify.py --test-db sqlite
   ```
   > Use apenas para feedback rápido de fatia; não exercita `ilike` UTF-8 do PostgreSQL nem busca vetorial `pgvector`.

---

## 4. Troubleshooting

- **`Postgres de teste indisponível para '--test-db postgres'`:** Execute `bash docker/dev.sh up` antes de rodar `verify.py --test-db postgres`, ou defina `TEST_DATABASE_URL` explicitamente.
- **`SANDBOX_TEST_DB não pode ser igual a POSTGRES_DB`:** Ajuste `.env.sandbox` garantindo nomes distintos (`POSTGRES_DB=softforge_sandbox` e `SANDBOX_TEST_DB=softforge_sandbox_test`).
- **`DATABASE_URL=sqlite não é suportado em runtime`:** Em execução normal da API utilize PostgreSQL (ex.: sandbox); `TESTING=1` só deve estar ativo durante execuções de teste automatizado.
