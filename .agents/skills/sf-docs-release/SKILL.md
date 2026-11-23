---
name: sf-docs-release
description: Atualiza o manual público /docs do SoftForge após uma promoção, a partir do manifest gerado por scripts/sf-docs-release.py prepare. Use depois de /sf-atualiza-prod, quando houver docs pós-release pendentes.
---

# Skill: `sf-docs-release` — Docs pós-release (subagente)

Atualiza **apenas os capítulos afetados** do manual público `/docs` (PT + EN) depois de uma
promoção, agregando a atividade de **todas as tarefas da release**. Roda **só em `dev`**, nunca em
produção, e é **não bloqueante** em relação ao deploy.

## 1. Quando usar

- Depois de `/sf-atualiza-prod`, quando o script informar **"docs pós-release pendentes"**.
- Escopo: `softforge.redepronta.com`. Convenção de nomes `sf-*`.

## 2. Insumos (gerados pelo passo pós-promoção)

Em `staging/docs-release/<versão>/`:
- `manifest.json` — tarefas da release, `diff --stat`, capítulos candidatos com motivo.
- `PROMPT.md` — roteiro do subagente.
- `candidatos.md` — lista detalhada por capítulo.

Se o manifest não existir, gere-o:
```bash
python3 scripts/sf-docs-release.py prepare --version <vX.Y.Z> --with-task
```

## 3. Procedimento

1. **Provisionar a tarefa de docs e (re)gerar o manifest:**
   ```bash
   python3 scripts/sf-docs-release.py prepare --version <vX.Y.Z> --with-task
   ```
   Isso cria+planeja+assume uma tarefa `doc`/`infra` (marcador do `safety-gate`) e atualiza o
   manifest em `staging/docs-release/<versão>/`.
2. **Ler o manifest** e o `diff_stat`. Entender o que a release mudou de **estado permanente**.
3. **Decidir os capítulos realmente afetados.** Desconsidere candidatos que não alteraram o estado
   permanente (refactor interno, CSS, bugfix, performance). Precisão > recall.
4. **Atualizar os capítulos** em `docs/pt-br/` **e** `docs/en/`, mantendo o estilo e a estrutura
   existentes. **Não crie capítulo novo** — isso fica para revisão humana.
5. **Aplicar** (sincroniza o portal `/docs` e commita em `dev`):
   ```bash
   python3 scripts/sf-docs-release.py apply --version <vX.Y.Z>
   ```
   O commit sai como `docs(release): atualizar manual pos-release <vX.Y.Z> (<DOC-XXX>)` e a tarefa
   de docs é entregue via `submit`.

## 4. Guardrails

- **Nunca** tocar produção (`/var/www/softforge.redepronta.com`) nem o portal em runtime.
- **Nunca** alterar `verify.py`, `sync_docs_portal.py` ou criar capítulos.
- Se nenhum capítulo mudou de estado permanente, não commitar nada — apenas registrar a conclusão.
- A tarefa `doc` provisionada (`--with-task`) existe para satisfazer o marcador do `safety-gate`;
  edite `dev` somente enquanto ela estiver em `3. Em Execução`.

## 5. Fronteira com `/sf-atualiza-prod`

`/sf-atualiza-prod` **promove** o código e, no passo final, chama `prepare` (não bloqueante).
Esta skill é o **passo 2**: revisar o manual. São responsabilidades separadas.
