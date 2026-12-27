# Template Upstream & Repositório do Produto

> **Modelo:** o SoftForge é o **upstream** (framework). Cada produto (ex.: meu-produto) é um repositório próprio, **downstream**, que recebe as evoluções do framework via `git merge`.
> A estrutura foi desenhada para que esse merge não gere conflitos no código do produto.

---

## 1. Quem é dono de quê

| Caminho | Dono | No repositório do produto |
| :--- | :--- | :--- |
| `apps/api/src/slices/` | Framework | **Não editar.** Mudanças vão para o upstream |
| `apps/api/src/core/`, `main.py` | Framework | **Não editar** |
| `apps/api/alembic/versions/` | Framework (trilha `softforge`) | **Não editar** |
| `apps/api/src/app_slices/` | **Produto** | Slices do produto |
| `apps/api/alembic/versions_app/` | **Produto** (trilha `app`) | Migrações do produto |
| `.env`, `.env.prod` | **Produto** | Nunca versionados |

O framework nunca escreve em `app_slices/` nem em `versions_app/`, então o `git merge` do upstream não toca nesses arquivos.

---

## 2. Criar o repositório do produto (uma vez)

```bash
git clone <url-do-softforge> meu-produto && cd meu-produto
git remote rename origin softforge-upstream
git remote add origin <url-do-repo-do-produto>
git push -u origin master
```

## 3. Desenvolver no produto

```bash
# Slice do produto -> src/app_slices/invoices (router e models registrados automaticamente)
python tools/scripts/slice_scaffold.py --name invoices --app

# Migração do produto -> alembic/versions_app (trilha "app")
python tools/scripts/migrate.py makemigrations "add invoices" --app

# Aplica as duas trilhas
python tools/scripts/migrate.py upgrade        # alembic upgrade heads
```

A primeira migração `--app` cria a trilha `app` ancorada no head atual do framework, porque tabelas do produto costumam ter FK para `users`/`workspaces`.

## 4. Receber atualizações do framework

```bash
git fetch softforge-upstream
git merge softforge-upstream/master
python tools/scripts/verify.py
python tools/scripts/migrate.py upgrade        # aplica migrações novas do framework e do produto
```

Se o upstream publicou uma migração nova, ela entra na trilha `softforge` e a trilha `app` continua intacta: são dois heads independentes. Esse cenário é coberto por `apps/api/tests/test_migration_tracks.py`.

---

## 5. Como funciona por dentro

- **Rotas e models:** `src/core/discovery.py` importa todo `router.py`/`models.py` de `src/slices/*` e `src/app_slices/*`, nessa ordem e em ordem alfabética dentro de cada pacote. Um slice do produto com o mesmo nome de um do framework impede a aplicação de iniciar (colisão de rotas e tabelas).
- **Migrações:** `alembic.ini` declara dois `version_locations`. A migração base do framework tem `branch_labels = ("softforge",)`. Por isso o comando é sempre `upgrade heads` (plural).

## 6. Pontos que ainda podem conflitar

- **Frontend:** as abas do dashboard são registradas manualmente em `apps/web/src/features/dashboard/DashboardLayout.tsx`. Um produto que adicione telas edita esse arquivo, que também muda no upstream.
- **`config.py`:** settings específicos do produto adicionados ali conflitam com mudanças do upstream. Prefira ler variáveis próprias dentro do slice do produto.
- **Docs e `AGENTS.md`:** se o produto customizar, resolva o conflito no merge.

> [!TIP]
> Precisa mudar algo em `src/slices/` para o produto? Faça a mudança no SoftForge (upstream), publique e faça o merge no produto. Corrigir direto no produto gera conflito em todo merge futuro.
