# `app_slices/`: slices do produto (downstream)

Esta pasta pertence ao **produto** (ex.: redepronta). O framework SoftForge (upstream) **nunca** coloca código aqui, então um `git merge softforge-upstream/main` não gera conflitos nesta pasta.

## Como criar um slice do produto

```bash
python tools/scripts/slice_scaffold.py --name invoices --app
```

Tudo é descoberto automaticamente, sem editar `main.py`:

| Arquivo | Descoberto por |
| :--- | :--- |
| `app_slices/<slice>/router.py` (expõe `router`) | `src/core/discovery.py` → registrado em `/api/v1` |
| `app_slices/<slice>/models.py` | `discover_and_import_models()` → Alembic e testes |
| `app_slices/<slice>/tests/` | pytest |

## Regras

- **Nome único:** um slice aqui não pode ter o mesmo nome de um slice de `src/slices/`. A aplicação se recusa a iniciar se houver colisão.
- **Migrações do produto** ficam em `alembic/versions_app/` (trilha `app`), e não em `alembic/versions/`:
  ```bash
  python tools/scripts/migrate.py makemigrations "add invoices" --app
  ```
- Para estender um slice do framework, prefira criar um slice novo aqui que use as dependências públicas dele, em vez de editar `src/slices/`. Toda edição em `src/slices/` vira conflito potencial no próximo merge do upstream.
