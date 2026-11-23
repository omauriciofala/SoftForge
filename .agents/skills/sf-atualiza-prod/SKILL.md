---
name: sf-atualiza-prod
description: Fluxo oficial de promoção Dev-First do SoftForge (softforge.redepronta.com) para produção, self-contained no projeto. Use exclusivamente quando o operador enviar o comando /sf-atualiza-prod.
---

# Skill: `/sf-atualiza-prod` — Promoção Oficial do SoftForge

Comando canônico do **próprio projeto** para promover `dev` → produção do
`softforge.redepronta.com`. Substitui, para este domínio, o `/atualizar-produção` do
CoreDebian. O script é **self-contained** (sem dependência da lógica multi-domínio do
CoreDebian) e reside em `scripts/sf-atualiza-prod.sh`.

> **Regra de Ouro (`Dev-First`):** todo trabalho permanece em `dev`. Produção **nunca** é
> editada à mão. A promoção só ocorre quando o operador enviar explicitamente
> **`/sf-atualiza-prod`**.

## 1. Quando usar

- **Somente** quando o operador enviar o comando **`/sf-atualiza-prod`**.
- Escopo exclusivo de `softforge.redepronta.com`. Outros domínios usam o
  `/atualizar-produção` do CoreDebian.

## 2. Pré-condições obrigatórias

1. **`dev` limpo (`Git Clean`):** todas as mudanças validadas commitadas em
   `/var/www/dev-softforge.redepronta.com` (branch `dev`).
2. **`4. Homologação` populada:** as entregas descritas na seção
   `## 🚧 [Em Homologação — DEV]` de
   `/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/softforge.redepronta.com/Change-log.md`.
3. **Guardrails verdes** em `dev`: `./tools/sf-cli/target/release/sf audit-design` e
   `python3 tools/scripts/verify.py`.

## 3. Execução

1. **Simular (`--dry-run`):**
   ```bash
   /var/www/dev-softforge.redepronta.com/scripts/sf-atualiza-prod.sh --dry-run
   ```
   Lista o `rsync` dev→prod e verifica drift de composição em `postgres`/`redis`
   (emitindo `[AVISO]` se houver recriação estrutural pendente).

2. **Promover (incrementa apenas o patch `.x`):**
   ```bash
   /var/www/dev-softforge.redepronta.com/scripts/sf-atualiza-prod.sh
   ```

3. **Janela de manutenção de dados (`--allow-data-recreate`):** use **exclusivamente**
   para alteração estrutural intencional dos serviços de dados (imagem de Postgres/Redis,
   variáveis de inicialização). Executa o backup canônico via `sudo` em modo *fail-fast*
   antes de recriar `postgres`/`redis`.

## 4. Comportamento

- **Proteção da camada de dados:** em promoções rotineiras, `softforge-prod-postgres` e
  `softforge-prod-redis` são preservados (`--no-recreate`); redes declaradas faltantes são
  conectadas a quente via `docker network connect`. Apenas `api`, `worker` e
  `whatsapp-gateway` são recriados (`--no-deps`).
- **Pipeline:** Git Clean → `rsync dev→prod` → commit/push em produção → injeção de
  `APP_VERSION` em `.env.prod` → `build`/`up` → `alembic upgrade heads` → healthcheck →
  **tag SemVer de patch (`vX.Y.z`)** → `promote-release` (4. Homologação → 5. Concluída) →
  atualização de `Change-log.md`/`Ficha-Tecnica.md`/`INDEX.md` no Obsidian.
- **Disponibilidade:** a API em produção opera em réplica única no `agy1`. **Nunca** declare
  "zero downtime". Promoções rotineiras: *sem recriação dos serviços de dados, com breve
  indisponibilidade apenas na troca do container da API e migrações*. Com
  `--allow-data-recreate`: *janela de manutenção de dados*.

## 5. Resposta obrigatória no chat

Ao concluir, responda **"Promoção para Produção concluída com sucesso!"** incluindo
obrigatoriamente a linha:
- **`Data e Hora:`** `DD/MM/AAAA às HH:MM` (horário local `America/Sao_Paulo` impresso pelo script).

## 6. Relação com o CoreDebian

- O branch `softforge` do `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` permanece
  **intocado** como rollback, mas não é mais o caminho oficial do projeto.
- Utilitários compartilhados (`db-backup.sh`, `sync-obsidian.sh`,
  `apply-container-limits.sh`) são chamados por caminho absoluto, sem modificação.
