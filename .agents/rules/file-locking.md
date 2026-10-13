# Regra de Engenharia: Protocolo de Lock de Arquivos para Multi-Agentes

> **Referência Canônica:** `.agents/rules/file-locking.md`  
> Esta regra é de observância obrigatória para qualquer agente autônomo de IA (Antigravity, Claude Code, Cursor, Copilot, Codex) ou script automatizado operando no repositório SoftForge.

---

## 1. Visão Geral e Propósito

Para viabilizar a colaboração paralela, segura e sem conflitos entre múltiplos agentes de IA no mesmo repositório, o SoftForge estabelece um **Protocolo Estrito de Lock de Arquivos**.

Este protocolo evita condições de corrida (*race conditions*), sobrescritas acidentais e edições concorrentes no mesmo arquivo de código.

---

## 2. As Regras Inegociáveis de Lock

### Regra 1: Verificação Prévia Obrigatória
- **Antes de editar qualquer arquivo**, o agente DEVE verificar se existe um lock ativo para o arquivo de destino em:
  ```text
  .locks/<caminho-normalizado>.lock
  ```
- **Se o lock existir e estiver ativo:**
  - O agente **NÃO PODE EDITAR** o arquivo.
  - O agente deve escolher outra tarefa disponível da fila ou aguardar a liberação do arquivo.

### Regra 2: Aquisição de Lock Imediata
- Ao selecionar um arquivo para alteração, o agente **DEVE criar o arquivo de lock correspondente antes de fazer qualquer alteração no conteúdo do arquivo alvo**.
- O lock é mantido dentro do diretório `.locks/` na raiz do repositório (ignorado pelo `.gitignore`).

### Regra 3: Invariante de Lock Único por Agente (Single Lock Invariant)
- Um agente **NUNCA mantém mais de um lock ativo simultaneamente**.
- Se um fluxo de trabalho precisar editar um segundo arquivo:
  1. O agente deve finalizar a edição do primeiro arquivo;
  2. Executar os testes rápidos necessários;
  3. **Liberar o lock do arquivo atual**;
  4. Somente então solicitar e adquirir o lock para o próximo arquivo.

### Regra 4: Liberação Imediata
- Ao concluir a edição do arquivo (ou se a tarefa falhar/for abortada por qualquer motivo), o agente **DEVE remover o arquivo de lock imediatamente**.
- Deixar arquivos de lock órfãos é uma violação grave de integridade operacional.

### Regra 5: Normalização Canônica e Determinística do Caminho (Decisão Explícita)
Para evitar que dois agentes gerem nomes de lock diferentes para o mesmo arquivo devido a variações de sistema operacional, separadores de diretório ou referências relativas vs absolutas, a normalização segue estritamente este pipeline determinístico:

1. **Caminho Relativo à Raiz:** O caminho do arquivo é sempre resolvido em relação à raiz do repositório Git (ex: `apps/api/src/slices/workspaces/router.py`). Nunca use caminhos absolutos como `C:\...` ou `V:\...`.
2. **Separador Padrão POSIX:** Todo separador de pasta `\` (Windows) é convertido em barra normal `/` (POSIX), sem `./` ou `/` inicial.
3. **Caixa Baixa (Case Insensitive):** Todo o caminho é convertido para minúsculas (`.lower()`). Isso garante que Windows (case-insensitive) e Linux/macOS (case-sensitive) gerem o mesmo hash/nome de lock.
4. **Substituição de Separadores por Duplo Hífen:** Todas as barras `/` e caracteres não alfanuméricos inseguros são substituídos por duplo hífen `--`.
5. **Extensão `.lock`:** Adiciona-se o sufixo `.lock`.

#### Tabela de Exemplos Canônicos de Normalização:
| Caminho Alvo Informado | Caminho Relativo Canônico | Arquivo de Lock Gerado em `.locks/` |
| :--- | :--- | :--- |
| `apps/api/src/slices/workspaces/router.py` | `apps/api/src/slices/workspaces/router.py` | `.locks/apps--api--src--slices--workspaces--router.py.lock` |
| `AGENTS.md` | `agents.md` | `.locks/agents.md.lock` |
| `.\apps\web\src\App.tsx` | `apps/web/src/app.tsx` | `.locks/apps--web--src--app.tsx.lock` |
| `tools/scripts/verify.py` | `tools/scripts/verify.py` | `.locks/tools--scripts--verify.py.lock` |

#### Conteúdo Estruturado do Lock (JSON UTF-8)
O arquivo de lock gerado deve conter metadados em formato JSON para auditoria e recuperação:
```json
{
  "file_path": "apps/api/src/slices/workspaces/router.py",
  "agent_id": "antigravity-0fa568eb",
  "task_id": "TASK-104",
  "acquired_at": "2026-10-13T18:50:00Z",
  "last_heartbeat": "2026-10-13T18:50:00Z",
  "timeout_seconds": 600
}
```

---

### Regra 6: Timeout e Protocolo de Assunção de Lock Travado (Decisão Explícita)
Se um agente sofrer pane, for cancelado pelo usuário ou for encerrado abruptamente sem remover o lock, o arquivo não pode permanecer bloqueado indefinidamente.

- **Tempo Limite Padrão (Timeout):** **10 minutos (600 segundos)**.
- **Critério de Lock Ativo:**
  Um lock é considerado **Ativo** se:
  $$\Delta t = (\text{tempo\_atual\_utc} - \text{last\_heartbeat}) < \text{timeout\_seconds}$$
  E o arquivo de lock tiver sido modificado recentemente no sistema de arquivos.
- **Critério de Lock Travado (Stale Lock):**
  Se $\Delta t \ge \text{timeout\_seconds}$, o lock é considerado **travado/abandonado (stale)**.
- **Procedimento de Assunção (Override Seguro):**
  1. O agente detecta que o lock existente está travado por expiração de tempo (> 10 minutos).
  2. O agente emite um log/aviso de recuperação:
     ```text
     [LOCK-OVERRIDE] Lock 'apps--api--src--main.py.lock' do agente anterior expirou (> 600s). Assumindo lock.
     ```
  3. O agente substitui o lock pelas suas próprias credenciais (`agent_id`, novo `acquired_at`) e prossegue com a edição.
- **Tarefas longas:** se a edição puder passar de 10 minutos, renove periodicamente com `file_lock.py heartbeat <arquivo> --agent <id>`, senão outro agente pode assumir o lock legitimamente.

### Garantias de Atomicidade
- **Criação:** o lock é criado com `os.open(O_CREAT | O_EXCL)`. Se dois agentes tentarem ao mesmo tempo, o sistema operacional garante que **exatamente um** vence.
- **Assunção de lock stale:** o agente precisa primeiro criar o guard exclusivo `<lock>.takeover` (também com `O_EXCL`), revalidar que o lock continua stale e só então substituí-lo. Um guard órfão (agente caiu no meio da assunção) é descartado após 30 segundos.
- **Gravações (renovação/heartbeat):** feitas em arquivo temporário + `os.replace`, para que leitores nunca vejam JSON parcial.
- **Nunca crie, edite ou apague arquivos em `.locks/` manualmente.** Use sempre `file_lock.py`; manipulação direta anula as garantias acima.
- Cobertura: `tools/tests/test_file_lock.py` (inclui disputas com 8 agentes simultâneos), executado pelo `verify.py`.

---

### Regra 7: Isolamento Estrutural e Arquitetura Vertical Slice
A melhor forma de evitar contenção de locks é projetar o código de forma independente:
- **Vertical Slices:** Cada funcionalidade reside em `apps/api/src/slices/<feature>/`. Agentes trabalhando em fatias diferentes (ex: `billing` vs `whatsapp`) nunca competem pelos mesmos arquivos.
- **Evitar Arquivos Centrais Monolíticos:** Centralize dependências em pontos de extensão modulares para evitar gargalos em arquivos compartilhados como roteadores globais.

---

## 3. Utilitário Oficial: `tools/scripts/file_lock.py`

O SoftForge provê um utilitário oficial em Python para gerenciar locks de forma segura e padronizada. Os agentes devem utilizá-lo via CLI ou importar suas funções auxiliares:

```bash
# Verificar status de lock de um arquivo:
python tools/scripts/file_lock.py check apps/api/src/slices/billing/router.py

# Adquirir lock para um arquivo (falha se já houver lock ativo):
python tools/scripts/file_lock.py acquire apps/api/src/slices/billing/router.py --agent agent-1 --task TASK-42

# Liberar lock de um arquivo:
python tools/scripts/file_lock.py release apps/api/src/slices/billing/router.py --agent agent-1

# Listar todos os locks correntes (ativos e expirados):
python tools/scripts/file_lock.py list

# Limpar locks expirados (stale):
python tools/scripts/file_lock.py clean
```
