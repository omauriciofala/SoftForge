# 28. Agentic App & Persistent Web PTY Terminal (`/app/agentico/*` — Tasks, Hermes, Antigravity CLI, Claude Code, Codex & OpenCode)

> **Native Module:** `apps/api/src/slices/terminal/` + `apps/web/src/features/terminal/TerminalView.tsx`  
> **Host Daemon (`agy1`):** `/home/mol/Dev/CoreDebian/scripts/softforge-pty-bridge.py` (`172.18.0.1:9129`)  
> **Frontend Emulator:** `@xterm/xterm` v6.0 + `@xterm/addon-webgl` + `@xterm/addon-fit`

---

## 1. Overview & Architecture

The **`terminal`** slice (`/:workspace/terminal`) provides a multi-session web terminal emulator with **true Keep-Alive** and a **1 MiB RingBuffer** per session. Sessions persist in the background on host `agy1` and replay instantaneously upon reconnection.

## 2. Available Profiles & Low-Latency Probe Responder

- **`hermes` (Hermes Agent TUI):** Runs `hermes --tui` on host `agy1`.
- **`agy` (Antigravity CLI):** Runs `~/.local/bin/agy` on host `agy1` with instant visual feedback and `< 1ms` local capability probe responses (`_intercept_terminal_probes`) so `/dev/tty` probes (`XTVERSION`, `DA1`, `DECRQM`, `OSC 10/11`) never time out over WebSockets.
- **`claude` (Claude Code CLI):** Runs `~/.local/bin/claude` (with configurable `--dangerously-skip-permissions` toggle in `terminal_claude` slice settings, `CLAUDE.md`, global Skills/MCPs, and interactive OAuth login) on host `agy1`.
- **`codex` (OpenAI Codex CLI):** Runs `/usr/local/bin/codex --no-daemon` (with configurable `--dangerously-bypass-approvals-and-sandbox` toggle in `terminal_codex` slice settings, `AGENTS.md`, `hooks.json` `safety-gate.py`, global Skills/MCPs, and automatic `codex login --device-auth` when unauthenticated) on host `agy1`.
- **`opencode` (OpenCode CLI):** Runs `~/.opencode/bin/opencode` connected to the shared background service (with configurable `--auto` toggle in `terminal_opencode` slice settings, `~/.config/opencode/{AGENTS.md,opencode.json,commands/skill.md,plugins/safety-gate.js}`, global Skills/MCPs, and `--prompt` task execution) on host `agy1`.
- **`host_bash` (Host Linux Bash):** Full operator shell on `agy1`.
- **`container_shell` (Container Shell):** Fallback shell inside the API container.
- **Task Code Tabs (`XXX-XXX`) for AI Agents, `#01` Sequencing in Console & Zero-Modal `+ Tarefa` / `+ Aba`:** Agent terminal views (`/ia/hermes`, `/ia/agy`, `/ia/claude`, `/ia/codex`, `/ia/opencode`) display unique `XXX-XXX` task codes (excluding ambiguous `0/O/1/I`) held ephemerally in memory until formal work starts (`create`/`claim`), never persisting unused tabs; closing a tab with an `interview` or `in_progress` task prompts to keep or cancel it, while `planned`, `review`, and `completed` tabs close freely without a modal. Meanwhile, `/ia/console` keeps local 2-digit sequential numbering (`#01`, `#02`, `#03`...), and `+ Tarefa` (on Agents) or `+ Aba` (on Console) spawns immediately without a modal.
- **Sidebar Agent Working Indicator (`IconLoader2`) & Semantic Sections:** In the expanded `Agêntico` App sidebar (`w-60`), menus are grouped into four semantic sections — **Orquestração** (`Tarefas`, `Skills`), **Agentes** (`Gemini` at `/ia/agy`, `Claude`, `Codex`, `OpenCode`), **Agentes Autônomos** (`Hermes`), and **Operação** (`Console`, `Comandos Rápidos`, `Perfis & Diretórios`) — collapsing to a continuous icon list (`w-14`), while **`Hermes`**, **`Gemini`**, **`Claude`**, **`Codex`**, and **`OpenCode`** display a spinning `<IconLoader2 />` (`text-primary`) immediately after their label whenever they have at least one `in_progress` `DevTask` assigned, showing the active `XXX-XXX` task code(s) and title(s) in the tooltip.
- **Global `Terminal de Agentes` TUI Drawer in the Top Bar (`AgentTerminalDrawer`):** Visible only to **`owner`** and **`admin`** roles from the Top Bar across any route (`DashboardLayout.tsx`), reusing `<EmbeddedTerminalPane />` shared with `TerminalView.tsx`. Opens in **`Desenvolvimento`** mode (alongside a **`Fluxos Autônomos (Em breve)`** placeholder) auto-starting **`OpenCode`** by default, keeps per-agent ephemeral PTY sessions alive across vertical tab switches, requires confirmation when closing busy sessions, promotes sessions to `/ia/<agente>` via `POST /api/v1/workspaces/{workspace_id}/terminal/sessions/{session_id}/promote`, and persists per-workspace agent visibility toggles (minimum 1 active) in `terminal_agent_settings` (migration `0062`) via `GET` / `PUT /api/v1/workspaces/{workspace_id}/terminal/agent-settings`.
