# Upstream Template & Product Repository

> **Model:** SoftForge is the **upstream** (framework). Each product (e.g. redepronta) lives in its own **downstream** repository and receives framework updates through `git merge`.
> The layout is designed so that this merge doesn't conflict with product code.

---

## 1. Who owns what

| Path | Owner | In the product repository |
| :--- | :--- | :--- |
| `apps/api/src/slices/` | Framework | **Don't edit.** Changes go upstream |
| `apps/api/src/core/`, `main.py` | Framework | **Don't edit** |
| `apps/api/alembic/versions/` | Framework (`softforge` track) | **Don't edit** |
| `apps/api/src/app_slices/` | **Product** | Product slices |
| `apps/api/alembic/versions_app/` | **Product** (`app` track) | Product migrations |
| `.env`, `.env.prod` | **Product** | Never committed |

The framework never writes to `app_slices/` or `versions_app/`, so an upstream `git merge` never touches those files.

---

## 2. Create the product repository (once)

```bash
git clone <softforge-url> redepronta && cd redepronta
git remote rename origin softforge-upstream
git remote add origin <product-repo-url>
git push -u origin main
```

## 3. Develop in the product

```bash
# Product slice -> src/app_slices/invoices (router and models registered automatically)
python tools/scripts/slice_scaffold.py --name invoices --app

# Product migration -> alembic/versions_app ("app" track)
python tools/scripts/migrate.py makemigrations "add invoices" --app

# Apply both tracks
python tools/scripts/migrate.py upgrade        # alembic upgrade heads
```

The first `--app` migration creates the `app` track anchored on the framework's current head, because product tables usually have foreign keys to `users`/`workspaces`.

## 4. Receive framework updates

```bash
git fetch softforge-upstream
git merge softforge-upstream/main
python tools/scripts/verify.py
python tools/scripts/migrate.py upgrade        # applies new framework and product migrations
```

When upstream ships a new migration, it lands on the `softforge` track and the `app` track stays intact: there are two independent heads. This scenario is covered by `apps/api/tests/test_migration_tracks.py`.

---

## 5. How it works

- **Routes and models:** `src/core/discovery.py` imports every `router.py`/`models.py` from `src/slices/*` and then `src/app_slices/*`, alphabetically within each package. A product slice with the same name as a framework slice stops the application from starting (route and table collision).
- **Migrations:** `alembic.ini` declares two `version_locations`. The framework's base migration has `branch_labels = ("softforge",)`. That's why the command is always `upgrade heads` (plural).

## 6. Places that can still conflict

- **Frontend:** dashboard tabs are registered manually in `apps/web/src/features/dashboard/DashboardLayout.tsx`. A product that adds screens edits this file, which also changes upstream.
- **`config.py`:** product-specific settings added there will conflict with upstream changes. Prefer reading the product's own variables inside the product slice.
- **Docs and `AGENTS.md`:** if the product customizes them, resolve the conflict during the merge.

> [!TIP]
> Need to change something in `src/slices/` for the product? Make the change in SoftForge (upstream), publish it, and merge it into the product. Patching it directly in the product creates a conflict on every future merge.
