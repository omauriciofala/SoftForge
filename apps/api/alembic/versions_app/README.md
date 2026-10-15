# `versions_app/`: migrações do produto (trilha `app`)

Migrações dos slices em `src/app_slices/` ficam aqui. O framework SoftForge (upstream) **nunca** escreve nesta pasta, e as migrações dele ficam em `../versions/` (trilha `softforge`).

```bash
# Cria a revisão na trilha certa (a primeira revisão já cria o branch "app"
# dependendo do head atual do framework, porque tabelas do produto costumam ter FK para workspaces/users)
python tools/scripts/migrate.py makemigrations "add invoices" --app

# Aplica as duas trilhas
python tools/scripts/migrate.py upgrade      # = alembic upgrade heads
```

Com duas trilhas, sempre use `heads` (plural). `alembic upgrade head` (singular) falha com "Multiple heads".
