# Regra de Ouro: Documentação Contínua para IA (`Documentation-First` + Segundo Cérebro)

> **"Se não está documentado no ecossistema, para a IA não existe."**

---

## 1. Princípio Vital

O SoftForge é um framework **AI-Native** operado por humanos e agentes autônomos (`Antigravity` e `Hermes`). Toda nova fatia vertical, decisão arquitetural ou migração de legado deve manter a documentação viva sincronizada com o código.

---

## 2. Locais Canônicos de Documentação

1. **No Segundo Cérebro do Servidor `agy1` (`/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/<dominio>/`):**
   - **`Ficha-Tecnica.md`**: Arquitetura, URLs Prod/Dev, containers, portas e caminhos em `/var/www/` e `/var/repo/`.
   - **`Glossario.md`** (Skill `domain-modeling`): Linguagem Ubíqua do domínio de negócio (livre de jargão de implementação).
   - **`ADRs/`**: Decisões arquiteturais relevantes (`NNNN-titulo.md`).
   - **`Planos/` e `Relatórios/`**: Planos de implementação/extração e relatórios pós-tarefa (`YYYY-MM-DD - <Título>.md`).
   - **`Change-log.md`**: Registro por versão SemVer (`vX.Y.Z`) + seção `## 🚧 [Em Homologação — DEV]`.

2. **No Repositório de Código (`/var/www/dev-<dominio>/`):**
   - **`apps/api/openapi.json`**: Exportado automaticamente via `python3 tools/scripts/export_openapi.py` (com `Field(description="...")` claros nos schemas Pydantic).
   - **`docs/pt-br/*.md` e Portal `/docs/*` (`apps/web/src/features/docs/docsData.ts`)**: Guias técnicos do projeto em **Português (PT-BR)** como idioma padrão (e `docs/en/*.md` quando aplicável). Sempre que criar ou evoluir uma fatia, atualize `docs/pt-br/` e execute `python3 tools/scripts/sync_docs_portal.py` (também executado automaticamente pelo `python3 tools/scripts/verify.py`) para sincronizar a rota `/docs/inicio-rapido` na SPA React.
   - **Build estático da documentação (Linux/Debian):**
     ```bash
     python3 tools/scripts/sync_docs_portal.py
     cd docs && npx vitepress build
     ```
