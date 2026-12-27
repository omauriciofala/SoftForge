# Fluxo de Desenvolvimento com IA

> **Como Agentes Autônomos e Engenheiros Constroem no SoftForge**  
> *Cursor, Antigravity, Claude Code, GitHub Copilot e Modelos LLM.*

---

## 1. O Papel do `AGENTS.md` na Raiz

Ao abrir este repositório em ferramentas como Cursor, Claude Code ou Antigravity, o arquivo [AGENTS.md](https://github.com/omauriciofala/SoftForge/blob/master/AGENTS.md) funciona como a **Constituição do Projeto** para o modelo de linguagem:
- Ele define as regras que a IA NUNCA deve quebrar.
- Explica o padrão das fatias verticais e convenções de nomenclatura.
- Estabelece os guardrails que o modelo precisa executar antes de entregar o código pronto.

---

## 2. O Ciclo Determinístico em 7 Etapas

Quando você pedir a uma IA para implementar qualquer funcionalidade (ex: *"Crie um módulo de assinaturas e planos com checkout"*), a IA seguirá este fluxo determinístico:

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Desenvolvedor
    participant AI as Agente de IA
    participant Tool as slice_scaffold.py
    participant Code as apps/api/src/slices/
    participant Gate as tools/scripts/verify.py

    Dev->>AI: "Crie a fatia vertical de assinaturas"
    AI->>Tool: python tools/scripts/slice_scaffold.py --name subscriptions
    AI->>Code: Implementa Schemas Pydantic & Models SQLAlchemy
    AI->>Code: Implementa Lógica de Negócio e Endpoints
    AI->>Code: Cria Testes de Integração com SQLite in-memory
    AI->>Code: Sincroniza OpenAPI (export_openapi.py) e Documentação
    AI->>Gate: Executa python tools/scripts/verify.py
    Gate-->>AI: Sucesso: 100% dos testes, linters e contratos aprovados
    AI->>Dev: Entrega concluída com garantia de integridade!
```

---

## 3. Diretrizes de Engenharia de Andrej Karpathy para IA

O SoftForge integra nativamente a filosofia de engenharia de software assistida por LLMs formulada por **Andrej Karpathy** (pesquisador e ex-diretor de IA na Tesla e cofundador da OpenAI).

A regra fica em `.agents/rules/karpathy-guidelines.md` e estabelece 4 pilares:

```mermaid
flowchart TD
    P1["1. Pense Antes de Codificar<br/>(Contexto & Arquitetura)"] --> P2["2. Simplicidade Primeiro<br/>(Código Mínimo Viável)"]
    P2 --> P3["3. Mudanças Cirúrgicas<br/>(Toque Apenas no Necessário)"]
    P3 --> P4["4. Execução Orientada a Metas<br/>(Verificação Automatizada)"]
    P4 --> P5["Entrega de Alta Confiabilidade<br/>(Zero Alucinações e Drift)"]
```

### 1. Pense Antes de Codificar (Think Before Coding)
- **Inspeção de Contexto:** Antes de alterar código, a IA lê arquivos de schema, rotas existentes e entidades do banco.
- **Exposição de Trade-offs:** Em decisões ambíguas (ex: banco relacional vs Redis, síncrono vs background worker), a IA apresenta prós e contras antes de codificar.
- **Defesa da Arquitetura:** O modelo recusa designs que quebrem o isolamento das fatias verticais ou violem o multi-tenancy (`workspace_id`).
- **Esclarecimento:** Se uma especificação estiver incompleta, a IA faz perguntas diretas em vez de assumir intenções.

### 2. Simplicidade em Primeiro Lugar (Simplicity First)
- **Código Mínimo:** Implementa a solução mais direta e robusta sem código especulativo.
- **Zero Abstrações Prematuras:** Proibido criar repositórios genéricos ou camadas extras não solicitadas.
- **Linearidade:** Prefere fluxos claros e idiomáticos a padrões rebuscados.

### 3. Modificações Cirúrgicas (Surgical Changes)
- **Escopo Restrito:** Apenas os arquivos e linhas necessários para o objetivo são modificados.
- **Respeito ao Legado:** NUNCA reformata código alheio, reorganiza imports fora do escopo ou altera estilos estabelecidos.
- **Preservação Documental:** Todos os comentários, docstrings e manuais existentes são conservados.
- **Rastro Limpo:** Remove scripts temporários, prints de depuração e rascunhos antes de finalizar.

### 4. Execução Orientada a Metas e Verificação (Goal-Driven Execution)
- **Critérios Objetivos:** Define antecipadamente o teste de sucesso.
- **Testes Automatizados:** Testes de integração em `tests/test_<feature>_slice.py` com SQLite em memória.
- **Portão Único:** Executa o script mestre `python tools/scripts/verify.py` e só conclui após aprovação de 100%.

---

## 4. Matriz de Compatibilidade Multi-IA

O SoftForge provê pontes de descoberta universais para qualquer assistente de IA do mercado:

| Assistente / Ferramenta | Ponto de Entrada | Função |
| :--- | :--- | :--- |
| **Google Antigravity** | `.agents/rules/karpathy-guidelines.md` | Regras ativas em tempo real na edição |
| **Claude Code** | `CLAUDE.md` | Configuração raiz e atalhos de comando |
| **Cursor & Windsurf** | `AGENTS.md` e `.agents/rules/` | Instruções mestras e regras hierárquicas |
| **GitHub Copilot** | `.github/copilot-instructions.md` | Prompts de contexto para chat e inline |
| **LLMs Universais** | `AGENTS.md` | Constituição mestra no topo do repositório |

---

## 5. Scaffolder & Inicialização de Projetos com IA

Ao inicializar qualquer novo projeto ou criar uma fatia vertical com o SoftForge, o ambiente de IA é configurado automaticamente:

### Sincronização Geral de IA:
```bash
# Inicializa ou atualiza skills e regras de IA em qualquer pasta de projeto
python tools/scripts/init_project_ai.py
```

### Criando fatias verticais com suporte a IA:
```bash
# Cria o esqueleto completo da fatia com lembretes Karpathy
python tools/scripts/slice_scaffold.py --name invoices

# Ou inicialize as regras e skills diretamente pelo scaffolder:
python tools/scripts/slice_scaffold.py --init-ai
```

---

## 6. Prompts Recomendados para Guiar a IA

### Exemplo 1: Criando uma nova fatia
```text
Siga estritamente as diretrizes em AGENTS.md e os princípios Karpathy.
Execute o scaffold de uma nova fatia chamada 'invoices' usando tools/scripts/slice_scaffold.py.
Implemente os campos de valor, cliente_id, vencimento e status (pendente, pago, cancelado).
Adicione testes cobrindo todo o ciclo e execute verify.py para certificar a entrega.
```

### Exemplo 2: Adicionando uma regra a uma fatia existente
```text
Abra apps/api/src/slices/projects/.
Adicione um campo 'priority' com valores 'low', 'medium' e 'high' no schema e model de tarefas.
Atualize os testes correspondentes e certifique-se de que export_openapi.py e verify.py passem sem erros.
```

---

## 7. Protocolo de Concorrência e Lock de Arquivos para Multi-Agentes

Quando múltiplos agentes de IA ou engenheiros trabalham simultaneamente no repositório, o SoftForge estabelece um protocolo estrito de locking baseado em arquivos em `.locks/`:

### Regras Centrais:
1. **Verificação Prévia:** Antes de editar qualquer arquivo, o agente executa `python tools/scripts/file_lock.py check <arquivo>`. Se houver lock ativo, escolhe outra tarefa ou aguarda.
2. **Aquisição Antecipada:** Ao iniciar a edição, adquire o lock imediatamente (`python tools/scripts/file_lock.py acquire <arquivo>`).
3. **Lock Único por Agente:** Um agente nunca mantém mais de um lock ativo simultaneamente. Deve liberar o lock atual antes de editar o próximo arquivo.
4. **Liberação Imediata:** Ao concluir a edição ou se a tarefa falhar/for abortada, o lock deve ser liberado imediatamente (`python tools/scripts/file_lock.py release <arquivo>`).
5. **Normalização Canônica:** Caminhos são normalizados para minúsculas, padrão relativo à raiz POSIX e separadores substituídos por duplo hífen `--` (ex: `apps/api/src/main.py` -> `.locks/apps--api--src--main.py.lock`).
6. **Recuperação de Locks Travados (Stale):** Locks inativos por mais de 10 minutos (600s) são considerados travados por falha/interrupção e podem ser assumidos com override seguro.
7. **Isolamento por Fatias:** A arquitetura em fatias verticais (`apps/api/src/slices/`) minimiza dependências e previne contenção de locks em arquivos compartilhados.

---

## 8. Guardrails Acelerados (`verify.py` Paralelo, `--mode smart`, Caches e Recibo `HEAD`, `v1.1.57`)

O pipeline `python3 tools/scripts/verify.py` foi otimizado para reduzir o ciclo completo de validação mantendo cobertura integral:

- **Execução Paralela & Flags:**
  - Após a Fase 0 (`sf audit-design`, `check_skill_naming.py`, `verify-topology.sh`), as branches de **Backend** e **Frontend** executam em paralelo (`ThreadPoolExecutor`, desativável via `--no-parallel`).
  - **Modo inteligente (`--mode smart [--base <ref>]`):** analisa o diff Git e restringe testes pesados às fatias/features impactadas, fazendo fallback automático para `full` se alterar arquivos globais (`src/core/`, `alembic/`, `conftest.py`, `pyproject.toml`, `src/components/`, `package.json`, `vitest.config.ts`).
- **Aceleração de Suítes e Caches Persistentes:**
  - Backend: `bcrypt` usa `rounds=4` exclusivamente quando `TESTING=1`, `pytest-xdist` (`-n 3` paralelo / `-n 4` isolado) ativa apenas em SQLite in-memory (nunca em PostgreSQL compartilhado) e `conftest.py` executa truncate seletivo por tabela tocada no SQLite.
  - Frontend: Vitest roda com `happy-dom` (`// @vitest-environment jsdom` nos 4 testes legados específicos), `pool: "threads"` e plugin virtual leve para `@tabler/icons-react`.
  - Caches persistentes em `/tmp`: `mypy` (`/tmp/.softforge_mypy_cache`), `eslint --cache` (`/tmp/.softforge_eslintcache`) e `tsc --incremental` (`/tmp/.softforge_web.tsbuildinfo`).
- **Recibo por Commit `HEAD` Limpo:**
  - Aprovações com árvore Git limpa gravam recibo em `/tmp/softforge-verify-receipts/`, reaproveitado automaticamente em `dev_tasks.py submit` (ou ignorado sob demanda com `--force-verify`).
