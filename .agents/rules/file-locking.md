# Regra de Engenharia: Protocolo Condicional de Lock de Arquivos (`file_lock.py`)

> **Referência Canônica:** `.agents/rules/file-locking.md`

---

## 1. Quando Utilizar o `file_lock.py`

Graças à arquitetura em **Fatias Verticais (`apps/api/src/slices/<feature>/`)** e ao registro dinâmico no frontend (`apps/web/src/features/registry.tsx`), agentes trabalhando em fatias diferentes não disputam os mesmos arquivos.

1. **Fluxo Normal (Agente Único na Tarefa):**
   - Não é necessário executar `file_lock.py acquire/release` a cada arquivo editado. Priorize velocidade e conclua a entrega deixando o `git status` limpo (`Git Clean`).
2. **Fluxo de Coedição Simultânea (Múltiplos Agentes no Mesmo Módulo ao Mesmo Tempo):**
   - Quando dois agentes (`Antigravity` + `Hermes` ou subagentes paralelos) estiverem editando simultaneamente a mesma fatia ou arquivos compartilhados de `src/core/`, utilize o utilitário atômico `tools/scripts/file_lock.py`:
     ```bash
     python tools/scripts/file_lock.py check <arquivo>
     python tools/scripts/file_lock.py acquire <arquivo> --agent <id> --task <task>
     python tools/scripts/file_lock.py release <arquivo> --agent <id>
     ```
   - Locks expiram automaticamente após **10 minutos (600s)** sem heartbeat (`file_lock.py clean`).
