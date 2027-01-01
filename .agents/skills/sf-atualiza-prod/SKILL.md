---
name: sf-atualiza-prod
description: Fluxo oficial de promoção da master para produção do SoftForge (sf.redepronta.com) e seus frontends satélites 2ª geração declarados em deploy/satellites.json. Use exclusivamente quando o operador enviar o comando /sf-atualiza-prod.
---

# Skill: `/sf-atualiza-prod` — Promoção Oficial Unificada do SoftForge

Comando canônico do **próprio projeto** para promover a `master` do GitHub → produção de `sf.redepronta.com` **e** dos frontends satélites 2ª geração declarados em [`deploy/satellites.json`](../../../deploy/satellites.json) (como `carroz.redepronta.com`). O script é **self-contained** (sem dependência de scripts multi-domínio do host) e reside em `scripts/sf-atualiza-prod.sh`.

> **Regra de Ouro:** só vai para produção o que está na `master` do GitHub. Produção **nunca** é
> editada à mão. A promoção só ocorre quando o operador enviar explicitamente
> **`/sf-atualiza-prod`**.
>
> **Origem do código:** o script mantém uma cópia própria de cada repositório em
> `SOFTFORGE_RELEASE_ROOT` (padrão `~/.local/share/softforge-release`) e a iguala à `master` a cada
> uso. Não lê nenhuma pasta de desenvolvimento. **Não edite essa cópia:** o que estiver nela é descartado.

## 1. Quando usar

- **Somente** quando o operador enviar o comando **`/sf-atualiza-prod`**.
- Cobre `sf.redepronta.com` + todos os frontends satélites 2ª geração listados em `deploy/satellites.json`. Projetos legados congelados usam o fluxo de promoção próprio do host (ver `AGENTS.local.md`).

## 2. Pré-condições obrigatórias

1. **Mudanças na `master` do GitHub:** todas as mudanças validadas já na branch única **`master`** (no SoftForge Core, por Pull Request já juntado) do SoftForge e dos satélites em `deploy/satellites.json`. Commit que ficou só numa pasta local **não** é publicado.
2. **`5. Homologação` populada:** as entregas descritas na seção
   `## 🚧 [Em Homologação — DEV]` de
   `Change-log.md` na documentação do projeto (ver `AGENTS.local.md`).
3. **Guardrails verdes** em `dev`: `./tools/sf-cli/target/release/sf audit-design`,
   `python3 tools/scripts/verify.py` e `verify_cmd` de cada satélite alterado.

## 3. Execução

1. **Simular (`--dry-run`):**
   ```bash
   scripts/sf-atualiza-prod.sh --dry-run
   ```
   Busca a `master` de cada repositório, detecta diff inteligente por produto (`sf.redepronta.com` e satélites), lista os commits que vão sair e verifica drift de composição em `postgres`/`redis`.

2. **Promover (Core e Satélites: avança a tag-raiz vigente `vX.Y` + GitHub Release 1:1, faz checkout estrito da tag em produção e incrementa apenas a versão interna `vX.Y.z` em `.env.prod`):**
   ```bash
   scripts/sf-atualiza-prod.sh
   ```

3. **Janela de manutenção de dados (`--allow-data-recreate`):** use **exclusivamente**
   para alteração estrutural intencional dos serviços de dados (imagem de Postgres/Redis,
   variáveis de inicialização). Executa o backup canônico via `sudo` em modo *fail-fast*
   antes de recriar `postgres`/`redis`.

## 4. Comportamento (Promoção Inteligente por Diff)

- **Escopo por diff (modelo unificado Core + Satélites):**
  - Só o núcleo mudou → valida branch `master` e tag-raiz vigente (`vX.Y`, ex.: `v2.0`), move a tag-raiz + GitHub Release (`1 tag = 1 release`) para o commit homologado (ou respeita exatamente o commit da nova tag-raiz manual `v2.1` na virada de série), atualiza produção via `checkout --detach refs/tags/<ROOT_TAG>` (sem `rsync` de código) e incrementa a versão interna (`APP_VERSION` em `.env.prod` e `DevTasks`: `v2.0.x` ou reinício em `v2.1.1`).
  - Só satélite mudou → valida branch `master` e tag-raiz vigente (`v1.0`/`v2.0`), roda `verify_cmd`/build exatamente no commit alvo da tag (usando `git worktree` temporário em viradas de série), avança a tag-raiz + GitHub Release 1:1, estaciona produção em `checkout --detach refs/tags/<ROOT_TAG>`, sincroniza apenas o bundle `dist/`, grava `APP_VERSION` em `.env.prod`, valida healthcheck HTTP, executa `promote-release` (só das tarefas com o commit na versão) **sem reiniciar API/Worker/Postgres/Redis**.
  - Ambos mudaram → promove `sf.redepronta.com` e os satélites alterados na mesma janela, cada um com sua tag-raiz, GitHub Release e `.env.prod` próprios.
- **Conclusão das tarefas (`promote-release`):** no Core e nos satélites, só conclui tarefas em `5. Homologação` com o commit na versão publicada no repositório do produto (também quando entrou por merge). Tarefa sem commit, ou com commit fora da versão ou desconhecido, continua em Homologação. Lista vazia ou erro: nada é concluído e a publicação segue.
- **Variáveis obrigatórias:** o script para antes de alterar a produção se faltar no `.env.prod`:
  `FRONTEND_URL` (domínio da instalação) e `OAUTH_ALLOWED_RETURN_HOSTS` (login dos satélites); com `STORAGE_CLOUD_ENABLED=true`,
  `STORAGE_CLOUD_RCLONE_RC_URL` e `STORAGE_CLOUD_REMOTE_BASE`; com `STALWART_ADMIN_PASSWORD`, `STALWART_BASE_URL`;
  com `SOFTFORGE_PTY_BRIDGE_TOKEN`, `SOFTFORGE_PTY_BRIDGE_HOST`.
- **Ponte do Terminal:** ela só escuta em `127.0.0.1` por padrão. No serviço do host, defina
  `SOFTFORGE_PTY_BRIDGE_HOSTS` com o endereço que os contêineres alcançam.
- **Proteção da camada de dados:** em promoções rotineiras, `softforge-prod-postgres` e
  `softforge-prod-redis` são preservados (`--no-recreate`); redes declaradas faltantes são
  conectadas a quente via `docker network connect`. Apenas `api`, `worker` e
  `whatsapp-gateway` são recriados (`--no-deps`) quando o núcleo tem alterações.
- **Disponibilidade:** a API em produção opera em réplica única. **Nunca** declare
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

- **Versão Publicada:** `vX.Y.z` (tag-raiz `vX.Y`, `master <hash>`)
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
- **Versão Publicada:** `vX.Y.z` (tag-raiz `vX.Y`, `master <hash>`)
- **Ambiente:** `https://sf.redepronta.com/`

**O que foi implementado**
- Resumo funcional curto 1...
- Resumo funcional curto 2...

#### <satelite.dominio>
- **Versão Publicada:** `vX.Y.z` (tag-raiz `vX.Y`, `master <hash>`)
- **Ambiente:** `https://<satelite.dominio>/`

**O que foi implementado**
- Resumo funcional curto 1...
```

## 6. Utilitários do Host

- Backup canônico e limites de containers são utilitários do host, chamados pelo script por caminho configurável (`DB_BACKUP_SCRIPT`, `APPLY_CONTAINER_LIMITS`). Os caminhos reais ficam no `AGENTS.local.md`.
