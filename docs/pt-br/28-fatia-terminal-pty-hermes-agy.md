# 28. App Agêntico & Terminal Web PTY Persistente (`/app/agentico/*` — Tarefas, Hermes, Antigravity CLI, Claude Code, Codex & OpenCode)

> **Módulo Nativo:** `apps/api/src/slices/terminal/` + `apps/web/src/features/terminal/TerminalView.tsx` (integrado ao App **`Agêntico`** junto com `dev_tasks` em `/ia/tarefas/todas`)  
> **Host Daemon (`agy1`):** `/home/mol/Dev/CoreDebian/scripts/softforge-pty-bridge.py` (`softforge-pty-bridge.service` em `172.18.0.1:9129`)  
> **Emulador Frontend:** `@xterm/xterm` v6.0 + `@xterm/addon-webgl` + `@xterm/addon-fit`

---

## 1. Visão Geral e Arquitetura

A fatia **`terminal`** (`/:workspace/terminal`) oferece um emulador de terminal web multi-sessão com **Keep-Alive real** e **RingBuffer de 1 MiB** por sessão. Mesmo que o operador feche a aba do navegador ou troque de rota no SoftForge, os processos continuam rodando em background no servidor `agy1` e restauram instantaneamente a tela (`replay`) ao reconectar.

```text
Navegador (@xterm/xterm v6 + WebGL)
   │  WebSocket (/api/v1/workspaces/{id}/terminal/sessions/{sid}/ws)
   ▼
Container API SoftForge (apps/api/src/slices/terminal/service.py)
   │  TCP JSON-RPC autenticado via HMAC (172.18.0.1:9129)
   ▼
Host PTY Bridge Daemon (scripts/softforge-pty-bridge.py — systemd user service)
   ├── Perfil `hermes`    ➔ /home/mol/.hermes/hermes-agent/.hermes/bin/hermes --tui
   ├── Perfil `agy`       ➔ /home/mol/.local/bin/agy (Antigravity CLI)
   ├── Perfil `claude`    ➔ /home/mol/.local/bin/claude (Claude Code CLI)
   ├── Perfil `codex`     ➔ /usr/local/bin/codex (OpenAI Codex CLI)
   ├── Perfil `opencode`  ➔ /home/mol/.opencode/bin/opencode (OpenCode CLI — serviço compartilhado)
   ├── Perfil `host_bash` ➔ /bin/bash -l (Operador mol no host agy1)
   └── Fallback Container ➔ /bin/bash (Shell interno do container da API)
```

---

## 2. Perfis de Sessão Disponíveis

| Perfil (`id`) | Nome na UI | Alvo de Execução | Diretórios Permitidos (`ALLOWED_CWDS`) |
| :--- | :--- | :--- | :--- |
| `hermes` | **Hermes Agent TUI** | Host `agy1` (`hermes --tui`) | `/home/mol`, `/home/mol/Dev/CoreDebian`, `/var/www/dev-*` |
| `agy` | **Gemini** (`/ia/agy` · `agy`) | Host `agy1` (`~/.local/bin/agy`) | `/home/mol/Dev/CoreDebian`, `/home/mol`, `/var/www/dev-*` |
| `claude` | **Claude** (`claude`) | Host `agy1` (`~/.local/bin/claude`) | `/home/mol/Dev/CoreDebian`, `/home/mol`, `/var/www/dev-*` |
| `codex` | **Codex** (`codex`) | Host `agy1` (`/usr/local/bin/codex`) | `/home/mol/Dev/CoreDebian`, `/home/mol`, `/var/www/dev-*` |
| `opencode` | **OpenCode** (`opencode`) | Host `agy1` (`~/.opencode/bin/opencode`) | `/home/mol/Dev/CoreDebian`, `/home/mol`, `/var/www/dev-*` |
| `host_bash` | **Bash Host (`agy1`)** | Host `agy1` (`/bin/bash -l`) | `/home/mol/Dev/CoreDebian`, `/home/mol`, `/var/www/dev-*` |
| `container_shell` | **Shell Container API** | Container Docker (`softforge-api`) | Diretório raiz da aplicação no container |

---

## 3. Engenharia de Baixa Latência para TUIs (`Hermes`, `Agy CLI`, `Claude Code`, `Codex` & `OpenCode`)

TUIs modernas baseadas em Go/BubbleTea (`agy`), Rust (`codex`), Bun (`opencode`) e Node.js (`hermes --tui`, `claude`) emitem sondagens de capacidade (`XTVERSION \x1b[>q`, `DA1 \x1b[c`, `DECRQM \x1b[?2026$p` e `OSC 10/11`) logo na abertura do `/dev/tty`, esperando resposta em menos de 150ms. Para evitar timeouts causados pela latência de rede do WebSocket:

1. **Responder Local de Probes em `< 1ms` (`_intercept_terminal_probes`):** O daemon `softforge-pty-bridge.py` intercepta essas consultas diretamente no `master_fd` do host, responde em `< 1ms` (`\x1bP>|xterm(6.0.0)\x1b\\\x1b[?1;2c` e paleta RGB) e remove as sequências de consulta e de Synchronized Output (`?2026h/l`) antes de enviar os frames ao navegador.
2. **Normal Buffer Puro e Feedback Instantâneo:** No perfil `agy`, o bridge exibe feedback imediato (`⚡ Inicializando Antigravity CLI (agy)...`), suprime o splash transitório de 70ms em Alternate Screen (`?1049h -> ?1049l`) e desenha o banner colorido diretamente no Normal Buffer em ~1.3s. No perfil `claude`, a TUI oficial do Claude Code CLI (incluindo login OAuth interativo na 1ª sessão) é transmitida integralmente ao emulador e pode alternar `--dangerously-skip-permissions` na engrenagem da fatia (`terminal_claude`). No perfil `codex`, o OpenAI Codex CLI inicia via `--no-daemon` com suporte a `AGENTS.md`, `hooks.json` (`safety-gate.py`), Skills em `~/.codex/skills/`, fluxo automático `codex login --device-auth` quando ainda não autenticado e alternância de `--dangerously-bypass-approvals-and-sandbox` na engrenagem da fatia (`terminal_codex`). No perfil `opencode`, o OpenCode CLI conecta ao serviço compartilhado em background (`http://127.0.0.1:49374`, sem `--standalone`) com suporte a `~/.config/opencode/{AGENTS.md,opencode.json,commands/skill.md,plugins/safety-gate.js}`, Skills em `~/.config/opencode/skills/`, `--auto` configurável em `terminal_opencode` e `--prompt` para disparos de tarefas.
3. **Blindagem de Input e Composição PT-BR (`TerminalView.tsx`):**
   - Guarda contra delegação de eventos do React 18 em dead-keys/acentos (`ã`, `é`, `ç`, `ô`) e fallback `compositionend`.
   - Bloqueio de relatórios de mouse SGR (`SGR_MOUSE_RE`) e de respostas automáticas tardias do `xterm.js` (`TERM_PROBE_REPLY_RE`).
   - Canvas do terminal sempre escuro (`#0b0f17`) para legibilidade perfeita das paletas ANSI 24-bit tanto no Tema Claro quanto no Tema Escuro, com barra de controles compacta (Copiar, Colar, Redesenhar `SIGWINCH` e Tela Cheia).
4. **Abas com Código de Tarefa (`XXX-XXX`) em Agentes, Numeração `#01` no Console e Abertura Sem Modal (`+ Tarefa` / `+ Aba`):**
   - Nas telas de **Agentes de IA** (`/ia/hermes`, `/ia/agy`, `/ia/claude`, `/ia/codex` e `/ia/opencode`), cada aba exibe o **código alfanumérico único `XXX-XXX`** da tarefa (sem caracteres ambíguos `0/O/1/I`):
     - Ao abrir a aba, o código nasce **provisório em memória** (nunca gravado no banco durante conversas livres ou `/grill-me`; se fechar sem trabalho formal, nem a tarefa nem o código são salvos).
     - Assim que o agente executa `dev_tasks.py create` ou `claim`, a tarefa é persistida/vinculada e a aba passa a acompanhar dinamicamente o código ativo (assumindo `R3D-7F8` no `claim` ou gerando novo `XXX-XXX` em uma 2ª tarefa na mesma aba).
     - Ao tentar fechar uma aba com tarefa em **Entrevista (`interview`)** ou **Em Execução (`in_progress`)**, o modal pergunta se deseja manter para retomada posterior ou **Cancelar Tarefa**. Abas em **Plano (`planned`)**, **Homologação (`review`)** ou **Concluída (`completed`)** fecham livremente sem modal.
   - No **Console operacional** (`/ia/console` — Bash Host / Container), as abas mantêm a numeração sequencial local de 2 dígitos (`#01`, `#02`, `#03`...).
   - Clicar em **`+ Tarefa`** (nos Agentes) ou **`+ Aba`** (no Console) abre instantaneamente uma nova sessão do respectivo Agente ou Console selecionado na Sidebar, sem abrir modal redundante de escolha de perfil ou diretório, utilizando o `default_cwd` configurado na engrenagem da fatia (`SliceSettingsDrawer`).
5. **Indicador de Execução na Sidebar do App `Agêntico` (`IconLoader2`):**
   - Na Sidebar aberta (`w-60`) do App `Agêntico`, os agentes **`Hermes`**, **`Gemini`** (`/ia/agy`), **`Claude`**, **`Codex`** e **`OpenCode`** exibem automaticamente um ícone giratório `<IconLoader2 />` (`text-primary`) imediatamente após o nome sempre que existir ao menos uma `DevTask` com status `Em Execução` (`in_progress`) atribuída àquele agente, detalhando no tooltip os respectivos códigos `XXX-XXX` e títulos das tarefas.
6. **Organização Semântica da Sidebar do App `Agêntico` (`ZONA 1.3`):**
   - Os menus laterais do App `Agêntico` são agrupados por objetivo em 4 seções fixas na barra aberta (`w-60`): **`Orquestração`** (`Tarefas`, `Skills`), **`Agentes`** (`Gemini` em `/ia/agy`, `Claude`, `Codex`, `OpenCode`), **`Agentes Autônomos`** (`Hermes`) e **`Operação`** (`Console`, `Comandos Rápidos`, `Perfis & Diretórios`), mantendo lista contínua de ícones quando recolhida (`w-14`).
7. **Drawer TUI Global `Terminal de Agentes` na Barra Superior (`AgentTerminalDrawer`):**
   - Acessível em qualquer rota via ícone na Top Bar (`DashboardLayout.tsx`) exclusivamente para papéis **`owner`** e **`admin`** (oculto para `member`), reutilizando o componente extraído `<EmbeddedTerminalPane />` compartilhado com `TerminalView.tsx`.
   - Abre no modo **`Desenvolvimento`** (com placeholder **`Fluxos Autônomos (Em breve)`**) iniciando automaticamente uma sessão PTY efêmera do **`OpenCode`** por padrão, com **abas verticais** que mantêm as sessões de cada agente vivas ao alternar entre perfis, confirmação ao fechar em estado ocupado e ação **Abrir no Console** (`POST /api/v1/workspaces/{workspace_id}/terminal/sessions/{session_id}/promote`) para promover a sessão para `/ia/<agente>`.
   - Inclui o painel **Gerenciar agentes** para habilitar/ocultar individualmente os 5 agentes por workspace (preservando ao menos 1 agente ativo) com persistência em `terminal_agent_settings` (migração `0062`) via `GET` / `PUT /api/v1/workspaces/{workspace_id}/terminal/agent-settings`.
