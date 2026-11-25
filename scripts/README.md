# `scripts/` — Scripts nativos do SoftForge (`sf-*`)

Pasta canônica dos **scripts próprios do SoftForge**. Convenção: scripts nativos usam o
prefixo **`sf-*`**, alinhados ao CLI nativo em Rust (`tools/sf-cli/.../sf`).

## Convenção

- **Scripts nativos** → `scripts/sf-<nome>.sh` (ou `.py`).
- **Skills nativas** → `.agents/skills/sf-<nome>/SKILL.md`.
- Scripts de **tooling de build/teste** (pipeline) permanecem em `tools/scripts/`
  (`verify.py`, `export_openapi.py`, `migrate_docs_etl.py`, `dev_tasks.py`, …).
- Scripts de **ops do servidor `agy1`** específicos do projeto podem residir aqui ou em
  `deploy/agy1/` (ex.: `dev-env.sh`, `verify-spa.sh`).

## Scripts

| Script | Comando | Descrição |
|---|---|---|
| `sf-atualiza-prod.sh` | `/sf-atualiza-prod` | Promoção oficial `dev` → produção do SoftForge (self-contained, sem dependência da lógica multi-domínio do CoreDebian). |
| `sf-docs-release.py` | `/sf-docs-release` | Docs pós-release: agrega as tarefas da release + `git diff`, mapeia `target_files`/slice → capítulos candidatos e gera o manifest para o subagente revisar o manual. |

## `sf-docs-release.py`

```bash
# Gera o manifest da release (e provisiona a tarefa de docs para o subagente)
python3 scripts/sf-docs-release.py prepare --version vX.Y.Z --with-task

# Sincroniza o portal /docs e commita os capítulos atualizados
python3 scripts/sf-docs-release.py apply --version vX.Y.Z

# Verificação determinística (sem rede)
python3 scripts/sf-docs-release.py selftest
```

Passo final **não bloqueante** de `sf-atualiza-prod.sh`: gera `staging/docs-release/<versão>/`
(`manifest.json`, `PROMPT.md`, `candidatos.md`) para o subagente da skill `sf-docs-release`.

## `sf-atualiza-prod.sh`

```bash
# Simulação (não altera produção)
scripts/sf-atualiza-prod.sh --dry-run

# Promoção oficial (incrementa apenas o patch .x)
scripts/sf-atualiza-prod.sh

# Janela de manutenção de dados (backup canônico + recriação de postgres/redis)
scripts/sf-atualiza-prod.sh --allow-data-recreate
```

Escopo **exclusivo** de `softforge.redepronta.com`. Utilitários compartilhados
(`db-backup.sh`, `sync-obsidian.sh`, `apply-container-limits.sh`) são chamados por caminho
absoluto e podem ser sobrescritos por variável de ambiente.
