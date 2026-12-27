# Como Contribuir com o SoftForge

Obrigado pelo interesse! Este guia resume o necessário para enviar uma contribuição.

## Ambiente local

```bash
bash docker/dev.sh up
python3 tools/scripts/verify.py
```

A stack sobe pronta em `http://localhost:5173`, com um usuário de teste para cada papel e sem senha. Detalhes em [`docker/README.md`](docker/README.md).

- **API:** Python 3.12, FastAPI, SQLAlchemy 2 e Alembic, em `apps/api/`.
- **Web:** React 19, Vite e Tailwind v4, em `apps/web/`.
- Os testes da API usam SQLite em memória por padrão. Para usar PostgreSQL, defina `TEST_DATABASE_URL`.

## Arquitetura

- **Vertical Slices:** cada funcionalidade fica em `apps/api/src/slices/<feature>/` (`schemas.py`, `models.py`, `service.py`, `router.py`, `tests/`) e em `apps/web/src/features/<feature>/`.
- Routers e models são descobertos automaticamente: não registre nada em `main.py`.
- Toda consulta com escopo de workspace filtra por `workspace_id` e protege a rota com `require_workspace_role(...)`.
- Para criar uma fatia nova: `python tools/scripts/slice_scaffold.py --name <feature>`.

## Fluxo de contribuição

O repositório tem uma única branch, a `master`, que é sempre o desenvolvimento. A produção é a tag vigente (`vX.Y`, ex.: `v2.0`).

1. Faça um fork e crie, nele, uma branch a partir de `master`.
2. Escreva testes de integração para o comportamento novo.
3. Se a mudança altera como o sistema funciona, atualize a página correspondente em `docs/` no mesmo pull request. Para ver o site: `cd docs && npm ci && npm run dev`.
4. Rode `python3 tools/scripts/verify.py` e garanta que tudo passa.
5. Use commits no formato `tipo(escopo): descrição` (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`).
6. Abra o Pull Request **contra `master`**. O merge exige os testes `api` e `web` verdes e é feito apenas pelo mantenedor. A promoção para produção avança a tag vigente e é feita apenas pelo mantenedor.

Agentes de IA que trabalham para o mantenedor seguem o [`AGENTS.md`](AGENTS.md): branch temporária neste repositório e PR aberto pelo robô do próprio agente, como `claudesf[bot]`.

## Segurança

Nunca reporte vulnerabilidades em issues públicas. Siga o [`SECURITY.md`](SECURITY.md).

## Conduta

Ao participar, você concorda com o [Código de Conduta](CODE_OF_CONDUCT.md).
