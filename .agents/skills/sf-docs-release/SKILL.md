---
name: sf-docs-release
description: Atualiza o Manual do Desenvolvedor (/developers no App Docs) após uma promoção, a partir do manifest gerado por scripts/sf-docs-release.py prepare. Use depois de /sf-atualiza-prod, quando houver docs pós-release pendentes.
---

# Skill: `sf-docs-release` — Docs pós-release (App Docs + MCP)

Atualiza **apenas as páginas afetadas** do livro público `manual-do-desenvolvedor` (`https://docs.redepronta.com/developers`) em **PT-BR** depois de uma promoção, agregando a atividade de **todas as tarefas da release**. A fonte é a pasta `docs/` do repositório, que muda no mesmo pull request do código: esta skill só copia para o App `Docs` o que a tag publicada traz.

## 1. Quando usar

- Depois de `/sf-atualiza-prod`, quando o script informar **"docs pós-release pendentes"**. Trabalhe na pasta que ele indicar: o manifest fica nela.
- Escopo: `sf.redepronta.com` / `docs.redepronta.com`. Convenção de nomes `sf-*`.

## 2. Insumos (gerados pelo passo pós-promoção)

Em `staging/docs-release/<versão>/`:
- `manifest.json` — tarefas da release, `diff --stat`, páginas candidatas em `manual-do-desenvolvedor`.
- `PROMPT.md` — roteiro do subagente com slugs candidatos e instruções MCP.
- `candidatos.md` — lista detalhada por página.

As candidatas saem das tarefas da release e dos arquivos alterados entre as tags (regras em `PATH_PAGE_RULES`,
mais as páginas alteradas no seed do manual). São um ponto de partida: confira o `diff_stat` por outras páginas.

Se o manifest não existir, gere-o:
```bash
python3 scripts/sf-docs-release.py prepare --version <vX.Y.Z> --with-task
```

`--with-task` mantém **uma** tarefa expressa por versão: rodar de novo reaproveita a existente (`doc_task_code` no manifest).

## 3. Procedimento

1. **Provisionar a tarefa de docs e (re)gerar o manifest:**
   ```bash
   python3 scripts/sf-docs-release.py prepare --version <vX.Y.Z> --with-task
   ```
2. **Ler o manifest** e o `diff_stat`. Entender o que a release mudou de **estado permanente**.
3. **Decidir as páginas realmente afetadas.** Desconsidere candidatos que não alteraram o estado
   permanente (refactor interno, CSS, bugfix, performance). Precisão > recall.
4. **Atualizar as páginas via MCP do SoftForge:**
   - Consulte o conteúdo atual via `get_docs_page` (`book_slug="manual-do-desenvolvedor"`, `page_slug="<slug>"`).
   - Compare com `docs/<slug>.md` na tag publicada e use esse texto. Se faltar algo, corrija `docs/` por pull request, não direto no App `Docs`.
   - Grave a atualização em **PT-BR** via `upsert_docs_page` (`book_slug="manual-do-desenvolvedor"`, `visibility="public"`, `status="published"`, informando `change_note="Release <vX.Y.Z>"`).
5. **Concluir a tarefa pós-release:**
   ```bash
   python3 scripts/sf-docs-release.py apply --version <vX.Y.Z>
   ```
   Entrega e conclui a tarefa vinculada, usando o commit da tag como referência. Rode só depois da revisão.

## 4. Guardrails

- **Nunca** tocar código de produção (clone em checkout da tag-raiz `vX.Y`) nem alterar `verify.py`.
- **Nunca** criar traduções `docs/en/`.
- Se nenhuma página mudou de estado permanente, apenas encerre a tarefa informando que não houve impacto no estado permanente.

## 5. Fronteira com `/sf-atualiza-prod`

`/sf-atualiza-prod` **promove** o código e, no passo final, chama `prepare` (não bloqueante).
Esta skill é o **passo 2**: revisar o Manual do Desenvolvedor via MCP do App `Docs`. São responsabilidades separadas.
