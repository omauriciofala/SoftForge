---
name: observa-softforge.redepronta.com
description: "Rotina de observação e monitoramento de logs do SoftForge disparada sob demanda pelo comando /observa-softforge.redepronta.com. Varre PRODUÇÃO (uso real) antes de DESENVOLVIMENTO (features/guardrails), usando um critério objetivo de logs, e devolve um relatório curto com prioridades. Processo manual: só executa quando o usuário chama o comando (sem daemon/cron contínuo)."
---

# Observador do SoftForge — `/observa-softforge.redepronta.com`

Skill que materializa o comando **`/observa-softforge.redepronta.com`**: rotina manual (sob demanda) de **monitoramento de logs** do projeto `softforge.redepronta.com`, no papel de observador de melhorias. Nunca executa sozinha; só quando o usuário digitar o comando ou pedir na sessão.

**Princípio central:** a verificação de logs contempla **produção primeiro** (uso do sistema em produção: containers `softforge-prod-*`, incidentes de negócio persistidos, erros 5xx/`unhealthy`), **depois desenvolvimento** (features novas, guardrails). Não é só "olhar o dev".

**Regra de escopo (obrigatória):** o observador do SoftForge cobre **somente o SoftForge** (containers `softforge-*` prod e dev + infra adjacente LEVE: `softforge-prod-postgres`/`softforge-prod-redis`). **NÃO** varrer outros projetos, nem containers/volumes/redes fora do namespace `softforge`, nem fazer inventário do host todo — mesmo que o usuário peça algo genérico. Fora do diretório `/var/www/dev-softforge.redepronta.com` o escopo pode mudar; quando estiver aqui, é só SoftForge.

**Falso-positivo de healthcheck (tratamento automático):** o bridge (`softforge-pty-bridge.py` no CoreDebian) marca `healthcheck_mismatch: true` em containers cujo healthcheck aponta para uma URL HTTP numa porta que o container **não expõe** (caso clássico: worker herdando o `/health` da API na 8000 — o worker não serve HTTP). O observador rebaixa isso para nota LOW de correção de compose, **não** para HIGH/CRITICAL — crítico fica reservado para `unhealthy` REAL (porta exposta e mesmo assim sem resposta). Sinais de `unhealthy` sem `healthcheck_mismatch` são reais e viram prioridade HIGH.

---

## Critério de monitoramento de logs (o que observar)

Ordem de varredura — **produção primeiro, dev em seguida**:

### 1. Produção (uso real)
- **Containers** `softforge-prod-*` (api/web/worker/whatsapp-gateway): status `healthy`/`unhealthy`; retirar `docker logs --tail`.
  - Sinal-chave: `unhealthy` — investigar se é **falso-positivo de healthcheck** (worker processa normal mas healthcheck não responde) ou real.
- **Incidentes de negócio persistidos** (via fila `record_system_incident_task` — ex.: `SLOW_REQUEST`, `INC-…`): listar os mais recentes; `SLOW_REQUEST` novo é sinal de degradação.
- **Erros de API (5xx)** e picos de `ERROR`/`WARNING` nos logs de prod.
- **Fila (worker):** `j_failed`/`j_retried` sustentados > 0 = investigar (linhas do log `recording health: … j_failed=N`).

### 2. Desenvolvimento
- Containers `softforge-dev-*`: `unhealthy`, erros novos.
- **Guardrails:** `./tools/sf-cli/target/release/sf audit-design` e `python3 tools/scripts/verify.py` — se falharem, regressão estrutural.

### 3. Infra adjacente (checagem leve)
- `softforge-prod-postgres` / `softforge-prod-redis`: `healthy`.
- Traefik/nginx (se aplicável): presença de 5xx sustentados.

---

## Sinais que acendem alerta (limiar → ação)

| Sinal | Limiar | Ação (no relatório) |
|---|---|---|
| Container `unhealthy` (prod) | qualquer | Prioridade ALTA; **exceto** `healthcheck_mismatch` (falso-positivo detectado automaticamente → nota LOW de correção de compose) |
| `j_failed` / `j_retried` > 0 sustentado | >0 em sucessivas leituras | MÉDIA; investigar fila |
| Incidente `SLOW_REQUEST` novo | qualquer novo | MÉDIA; citar `INC-…` e `request_id` |
| `ERROR` / 5xx em volume | >5/leitura em prod | ALTA |
| Guardrail falha (`audit-design`/`verify.py`) | qualquer | ALTA; não declarar vitória |

---

## Comportamento padrão ao detectar sinal

**Só reportar, não agir.** O relatório entrega o achado + **prioridade sugerida**; é o usuário quem decide o próximo passo (criar tarefa, corrigir, ignorar). Respeita o fluxo Dev-First: nenhuma correção é feita por iniciativa do observador.

Formato mínimo do relatório (curto, PT-BR):
1. **Produção** — healthcheck, incidentes recentes, erros/5xx, fila.
2. **Desenvolvimento** — healthcheck dev, guardrails.
3. **Prioridades sugeridas** — lista de 1-3 itens acionáveis com severidade.

---

## Como executar (fluxo)

1. Execute o utilitário oficial:
   ```bash
   python3 tools/scripts/observador.py
   ```
   Ele coleta ao vivo via Host Bridge o estado dos containers `softforge-prod-*` e `softforge-dev-*`, as métricas da fila do worker, os incidentes das últimas 24h do banco de Produção (`SystemIncident`) e o `sf audit-design`, persistindo automaticamente o relatório na tabela `observer_reports` (visível em `/auditoria/observador`).
2. Para cada container com indício (unhealthy/erro): `docker logs --tail <N>` e interpretar (não colar log inteiro no relatório — citar evidência curta).
3. Consultar incidentes persistidos de negócio e erros 5xx.
4. Rodar guardrails de dev (`python3 tools/scripts/verify.py`) quando pertinente.
5. Entregar relatório curto com prioridades. **Não** abrir tarefa nem corrigir sem o usuário pedir.

## Registro
- Cada execução pode ser registrada no Change-log do projeto no Obsidian (`5. Agêntico/Projetos/softforge.redepronta.com/Change-log.md`, seção Observações/Logs) se relevante.
- Manter `git status` limpo após a observação.
