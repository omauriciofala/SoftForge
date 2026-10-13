# AI-Assisted Development Workflow

> **How Autonomous Agents and Engineers Build with SoftForge**  
> *Cursor, Antigravity, Claude Code, GitHub Copilot, and LLMs.*

---

## 1. The Role of `AGENTS.md` at the Root

When opening this codebase in agentic tools like Cursor, Claude Code, or Google Antigravity, [AGENTS.md](../../AGENTS.md) acts as the **System Constitution**:
- It dictates architectural rules that the AI must never violate.
- It details slice boundaries and naming conventions.
- It establishes the deterministic quality gates before closing tasks.
- It anchors the model to the Canonical Skill [.agents/skills/karpathy-guidelines/SKILL.md](../../.agents/skills/karpathy-guidelines/SKILL.md).

---

## 2. The Deterministic 7-Step Loop

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant AI as AI Agent
    participant Tool as slice_scaffold.py
    participant Code as apps/api/src/slices/
    participant Gate as tools/scripts/verify.py

    Dev->>AI: "Create subscriptions vertical slice"
    AI->>Tool: python tools/scripts/slice_scaffold.py --name subscriptions
    AI->>Code: Implement Pydantic Schemas & SQLAlchemy Models
    AI->>Code: Implement Business Service & Endpoints
    AI->>Code: Write Integration Tests with in-memory SQLite
    AI->>Code: Sync OpenAPI (export_openapi.py) and Documentation
    AI->>Gate: Run python tools/scripts/verify.py
    Gate-->>AI: Success: 100% tests, linters & contracts passed
    AI->>Dev: Feature delivered with zero drift!
```

---

## 3. Andrej Karpathy LLM Coding Guidelines for SoftForge

SoftForge natively integrates the LLM-assisted programming philosophy pioneered by **Andrej Karpathy** (researcher, former Tesla Director of AI, and OpenAI co-founder).

The canonical skill resides in `.agents/skills/karpathy-guidelines/SKILL.md` and enforces 4 pillars:

```mermaid
flowchart TD
    P1["1. Think Before Coding<br/>(Context & Architecture)"] --> P2["2. Simplicity First<br/>(Minimum Viable Code)"]
    P2 --> P3["3. Surgical Changes<br/>(Touch Only What You Must)"]
    P3 --> P4["4. Goal-Driven Execution<br/>(Automated Verification)"]
    P4 --> P5["High-Trust Delivery<br/>(Zero Hallucinations & Zero Drift)"]
```

### 1. Think Before Coding (Context & Architecture)
- **Context Inspection:** Before writing code, the AI inspects schema files, existing endpoints, and database models.
- **Explicit Trade-offs:** For ambiguous designs (e.g., relational DB vs Redis, sync vs background queue), the AI surfaces pros and cons before coding.
- **Architectural Defense:** The model pushes back against designs that violate slice isolation or break multi-tenancy (`workspace_id`).
- **Clarification:** When specifications are ambiguous or incomplete, the AI asks targeted questions rather than guessing user intent.

### 2. Simplicity First (Minimum Viable Code)
- **Minimal Footprint:** Writes the cleanest, most direct code that completely solves the problem.
- **No Speculative Abstractions:** Generic repositories, factory layers, and unrequested configurability are prohibited.
- **Linearity:** Prefers linear, idiomatic Python and React over complex design patterns.

### 3. Surgical Changes (Touch Only What You Must)
- **Tight Scope:** Only files and lines essential to the task are edited.
- **Legacy Respect:** Never reformats untouched code, reshuffles imports, or overwrites existing styles.
- **Documentation Preservation:** All docstrings, inline comments, and guides are preserved and updated surgically.
- **Clean Tracks:** Removes debug logs, scratch scripts, and temporary files before presenting the final result.

### 4. Goal-Driven Execution (Deterministic Verification)
- **Objective Criteria:** Establishes verification metrics before touching code.
- **Automated Tests:** Comprehensive integration tests in `tests/test_<feature>_slice.py` using in-memory SQLite.
- **Unified Quality Gate:** Runs `python tools/scripts/verify.py` and only reports success when 100% of checks pass.

---

## 4. Multi-AI Compatibility Matrix

SoftForge provides universal discovery bridges for every major AI coding tool:

| Assistant / Tool | Discovery Entry Point | Role |
| :--- | :--- | :--- |
| **Google Antigravity** | `.agents/skills/karpathy-guidelines/SKILL.md` | Canonical progressive on-demand skill |
| **Google Antigravity & Rules** | `.agents/rules/karpathy-guidelines.md` | Active contextual editing rules |
| **Claude Code** | `CLAUDE.md` | Root workspace instructions & shortcuts |
| **Cursor & Windsurf** | `AGENTS.md` and `.agents/rules/` | Master instructions and hierarchical rules |
| **GitHub Copilot** | `.github/copilot-instructions.md` | Workspace chat & inline context prompts |
| **Universal LLMs** | `AGENTS.md` | Root-level system constitution |

---

## 5. Scaffolder & AI Project Initialization

When scaffolding a new project or adding vertical slices, the AI environment is automatically provisioned:

### Universal AI Sync:
```bash
# Initializes or refreshes all AI skills and rules in any target folder
python tools/scripts/init_project_ai.py
```

### Scaffolding Slices with AI Guidance:
```bash
# Creates the complete slice skeleton with Karpathy engineering reminders
python tools/scripts/slice_scaffold.py --name invoices

# Or bootstrap AI skills directly from the scaffolder:
python tools/scripts/slice_scaffold.py --init-ai
```

---

## 6. Recommended Prompts for Steering LLMs

### Example 1: Creating a new slice
```text
Strictly follow guidelines in AGENTS.md and Karpathy principles.
Scaffold a new vertical slice named 'invoices' using tools/scripts/slice_scaffold.py.
Implement amount, customer_id, due_date, and status (pending, paid, cancelled).
Include tests covering success and validation errors, then run verify.py to certify.
```

### Example 2: Updating an existing feature
```text
Navigate to apps/api/src/slices/projects/.
Add a 'priority' field ('low', 'medium', 'high') to tasks schema and model.
Update corresponding integration tests and ensure export_openapi.py and verify.py pass.
```

---

## 7. Multi-Agent Concurrency and File Locking Protocol

When multiple AI agents or engineers operate concurrently on the repository, SoftForge enforces a strict file-based locking protocol in `.locks/`:

### Core Rules:
1. **Pre-edit Check:** Before modifying any file, the agent verifies lock status via `python tools/scripts/file_lock.py check <file>`. If an active lock exists, select another task or wait.
2. **Pre-edit Acquisition:** Upon starting an edit, acquire the lock immediately (`python tools/scripts/file_lock.py acquire <file>`).
3. **Single Lock Invariant:** An agent must never hold more than one active lock simultaneously. It must release its current lock before requesting a new one.
4. **Immediate Release:** Upon completing the edit or when aborting/failing a task, release the lock immediately (`python tools/scripts/file_lock.py release <file>`).
5. **Canonical Normalization:** Paths are normalized to lowercase, repository-relative POSIX paths with directory separators converted to double hyphens `--` (e.g., `apps/api/src/main.py` -> `.locks/apps--api--src--main.py.lock`).
6. **Stale Lock Recovery (Timeout):** Locks inactive for more than 10 minutes (600s) are deemed stale/abandoned due to crash or interruption and can be safely overridden.
7. **Vertical Slice Isolation:** Vertical slice modularity (`apps/api/src/slices/`) naturally minimizes cross-agent file contention on shared resources.
