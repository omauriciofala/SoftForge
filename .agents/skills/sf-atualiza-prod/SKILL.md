---
name: sf-atualiza-prod
description: Fluxo oficial de promoção Dev-First do SoftForge (sf.redepronta.com) e seus frontends satélites 2ª geração declarados em deploy/satellites.json. Use exclusivamente quando o operador enviar o comando /sf-atualiza-prod.
---

# Skill: `/sf-atualiza-prod` — Promoção Oficial Unificada do SoftForge

Comando canônico do **próprio projeto** para promover `dev` → produção de `sf.redepronta.com` **e** dos frontends satélites 2ª geração declarados em [`deploy/satellites.json`](file:///var/www/dev2-sf.redepronta.com/deploy/satellites.json) (como `carroz.redepronta.com`). O script é **self-contained** (sem dependência da lógica multi-domínio do CoreDebian) e reside em `scripts/sf-atualiza-prod.sh`.

> **Regra de Ouro (`Dev-First`):** todo trabalho permanece em `dev`. Produção **nunca** é
> editada à mão. A promoção só ocorre quando o operador enviar explicitamente
> **`/sf-atualiza-prod`**.

## 1. Quando usar

- **Somente** quando o operador enviar o comando **`/sf-atualiza-prod`**.
- Cobre `sf.redepronta.com` + todos os frontends satélites 2ª geração listados em `deploy/satellites.json`. Projetos legados congelados permanecem usando o `/atualizar-produção` do CoreDebian.

## 2. Pré-condições obrigatórias

1. **`dev` limpo (`Git Clean`):** todas as mudanças validadas commitadas em
   `/var/www/dev2-sf.redepronta.com` (branch `dev`) e nos repositórios `dev_path` de todos os satélites em `deploy/satellites.json`.
2. **`5. Homologação` populada:** as entregas descritas na seção
   `## 🚧 [Em Homologação — DEV]` de
   `/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/<dominio>/Change-log.md`.
3. **Guardrails verdes** em `dev`: `./tools/sf-cli/target/release/sf audit-design`,
   `python3 tools/scripts/verify.py` e `verify_cmd` de cada satélite alterado.

## 3. Execução

1. **Simular (`--dry-run`):**
   ```bash
   /var/www/dev2-sf.redepronta.com/scripts/sf-atualiza-prod.sh --dry-run
   ```
   Detecta diff inteligente por produto (`sf.redepronta.com` e satélites), lista o `rsync` dev→prod e verifica drift de composição em `postgres`/`redis`.

2. **Promover (incrementa apenas o patch `.x` de cada produto alterado):**
   ```bash
   /var/www/dev2-sf.redepronta.com/scripts/sf-atualiza-prod.sh
   ```

3. **Janela de manutenção de dados (`--allow-data-recreate`):** use **exclusivamente**
   para alteração estrutural intencional dos serviços de dados (imagem de Postgres/Redis,
   variáveis de inicialização). Executa o backup canônico via `sudo` em modo *fail-fast*
   antes de recriar `postgres`/`redis`.

## 4. Comportamento (Promoção Inteligente por Diff)

- **Escopo por diff:**
  - Só `dev2-sf` mudou → promove apenas `sf.redepronta.com` (patch `vX.Y.z`).
  - Só satélite mudou → roda `verify_cmd`/`build` do satélite, sincroniza `dist/` para produção, publica tag própria (`v1.0.x`), valida healthcheck HTTP, executa `promote-release` e atualiza `Change-log.md` do satélite **sem reiniciar API/Worker/Postgres/Redis**.
  - Ambos mudaram → promove `sf.redepronta.com` e os satélites alterados na mesma janela, cada um com SemVer e `Change-log.md` próprios.
- **Proteção da camada de dados:** em promoções rotineiras, `softforge-prod-postgres` e
  `softforge-prod-redis` são preservados (`--no-recreate`); redes declaradas faltantes são
  conectadas a quente via `docker network connect`. Apenas `api`, `worker` e
  `whatsapp-gateway` são recriados (`--no-deps`) quando `dev2-sf` tem alterações.
- **Disponibilidade:** a API em produção opera em réplica única no `agy1`. **Nunca** declare
  "zero downtime". Promoções rotineiras de `sf.redepronta.com`: *sem recriação dos serviços de dados, com breve indisponibilidade apenas na troca do container da API e migrações*. Com `--allow-data-recreate`: *janela de manutenção de dados*. Promoção exclusiva de satélite SPA estático: *sem reinicialização da API*.

## 5. Resposta obrigatória no chat

Ao concluir, responda com **"Promoção para Produção concluída com sucesso!"** seguindo o
mesmo padrão funcional de `atualizar-producao` (Seção 3.4): metadados enxutos e bloco
**`### O que foi implementado`** com **2 a 5 bullets curtos em linguagem funcional/de
negócio** — **sem** lista de arquivos, símbolos ou detalhes internos de código (esses
permanecem no `Change-log.md`). **Nunca** declare "zero downtime" para `sf.redepronta.com`.

### Promoção de um único domínio

```markdown
**Promoção para Produção concluída com sucesso!**

- **Versão Publicada:** `vX.Y.z` (`dev <hash>` → `main <hash>`)
- **Data e Hora:** `DD/MM/AAAA às HH:MM`
- **Ambiente:** `https://<dominio>/`

### O que foi implementado
- Resumo funcional curto 1...
- Resumo funcional curto 2...
```

### Promoção multi-domínio (`sf.redepronta.com` + satélites na mesma janela)

Quando mais de um domínio de `deploy/satellites.json` for promovido na mesma janela,
mantenha o cabeçalho de sucesso com `Data e Hora` global (`America/Sao_Paulo` impresso pelo
script) e agrupe em **um subbloco por produto/domínio promovido**:

```markdown
**Promoção para Produção concluída com sucesso!**

- **Data e Hora:** `DD/MM/AAAA às HH:MM`

#### sf.redepronta.com
- **Versão Publicada:** `vX.Y.z` (`dev <hash>` → `main <hash>`)
- **Ambiente:** `https://sf.redepronta.com/`

**O que foi implementado**
- Resumo funcional curto 1...
- Resumo funcional curto 2...

#### <satelite.dominio>
- **Versão Publicada:** `vX.Y.z` (`dev <hash>` → `main <hash>`)
- **Ambiente:** `https://<satelite.dominio>/`

**O que foi implementado**
- Resumo funcional curto 1...
```

## 6. Relação com o CoreDebian

- O branch `softforge` do `/home/mol/Dev/CoreDebian/scripts/host/atualizar-producao.sh` permanece
  **intocado** como rollback, mas não é mais o caminho oficial do projeto.
- Utilitários compartilhados (`db-backup.sh`, `sync-obsidian.sh`,
  `apply-container-limits.sh`) são chamados por caminho absoluto, sem modificação.
