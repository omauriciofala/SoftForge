# 28. Agentic App & Persistent Web PTY Terminal (`/app/agentico/*` — Tasks, Hermes & Antigravity CLI)

> **Native Module:** `apps/api/src/slices/terminal/` + `apps/web/src/features/terminal/TerminalView.tsx`  
> **Host Daemon (`agy1`):** `/home/mol/Dev/CoreDebian/scripts/softforge-pty-bridge.py` (`172.18.0.1:9129`)  
> **Frontend Emulator:** `@xterm/xterm` v6.0 + `@xterm/addon-webgl` + `@xterm/addon-fit`

---

## 1. Overview & Architecture

The **`terminal`** slice (`/:workspace/terminal`) provides a multi-session web terminal emulator with **true Keep-Alive** and a **1 MiB RingBuffer** per session. Sessions persist in the background on host `agy1` and replay instantaneously upon reconnection.

## 2. Available Profiles & Low-Latency Probe Responder

- **`hermes` (Hermes Agent TUI):** Runs `hermes --tui` on host `agy1`.
- **`agy` (Antigravity CLI):** Runs `~/.local/bin/agy` on host `agy1` with instant visual feedback and `< 1ms` local capability probe responses (`_intercept_terminal_probes`) so `/dev/tty` probes (`XTVERSION`, `DA1`, `DECRQM`, `OSC 10/11`) never time out over WebSockets.
- **`host_bash` (Host Linux Bash):** Full operator shell on `agy1`.
- **`container_shell` (Container Shell):** Fallback shell inside the API container.
- **Sequential Numbered Tabs (`#01`, `#02`...) & Zero-Modal `+ Nova Aba`:** Each terminal slice in the `Agêntico` App Sidebar (`/app/agentico/agy`, `/app/agentico/hermes`, `/app/agentico/console`) displays sequential 2-digit tab labels (`#01`, `#02`, `#03`...) and spawns new tabs immediately upon clicking `+ Nova Aba` without a redundant profile selection modal.
