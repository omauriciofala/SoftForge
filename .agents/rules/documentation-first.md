# Regra de Ouro: Documentação Contínua para IA (`Documentation-First` + Segundo Cérebro)

> **"Se não está documentado no ecossistema, para a IA não existe."**

---

## 1. Princípio Vital

O SoftForge é um framework **AI-Native** operado por humanos e agentes autônomos (`Antigravity` e `Hermes`). Toda nova fatia vertical, decisão arquitetural ou migração de legado deve manter a documentação viva sincronizada com o código.

---

## 2. Locais Canônicos de Documentação

1. **No Segundo Cérebro do Servidor `agy1` (`/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/<dominio>/`):**
   - **`Ficha-Tecnica.md`**: Arquitetura, URLs Prod/Dev, containers, portas e caminhos em `/var/www/` e `/var/repo/`.
   - **`Glossario.md`** (Skill `sf-modelagem-dominio`): Linguagem Ubíqua do domínio de negócio (livre de jargão de implementação).
   - **`ADRs/`**: Decisões arquiteturais relevantes (`NNNN-titulo.md`).
   - **`Planos/` e `Relatórios/`**: Planos de implementação/extração e relatórios pós-tarefa (`YYYY-MM-DD - <Título>.md`).
   - **`Change-log.md`**: Registro por versão SemVer (`vX.Y.Z`) + seção `## 🚧 [Em Homologação — DEV]`.

2. **No Repositório de Código (`/var/www/dev-<dominio>/`):**
   - **`apps/api/openapi.json` & Referência Viva `/developers`**: Exportado automaticamente via `python3 tools/scripts/export_openapi.py` (com `Field(description="...")` claros nos schemas Pydantic) e publicado automaticamente em `/developers/openapi.json`, `/developers/openapi.yaml` e Scalar (`/developers/referencia`).
   - **App `Docs` (`https://docs.redepronta.com` + `/developers`, Admin em `/doc/*`)**: Manual do Desenvolvedor (estante pública `SoftForge` -> livro `manual-do-desenvolvedor`, 100% **PT-BR**) e base de conhecimento interna (Estantes, Livros, Capítulos e Páginas Markdown versionadas). O portal é um **manual de estado permanente** (*como o sistema funciona hoje*), não um changelog. Atualize páginas em `manual-do-desenvolvedor` via painel `/doc/manual-dev` ou MCP (`upsert_docs_page`) **apenas** quando mudar o estado permanente:

     | Tipo de mudança | Atualiza `manual-do-desenvolvedor` (App Docs)? |
     |---|---|
     | Nova fatia vertical | **Sim** |
     | Contrato/OpenAPI alterado | **Sim** |
     | Arquitetura, deploy ou topologia | **Sim** |
     | UX visível ao usuário final | **Sim** |
     | Refactor interno, CSS, bugfix, performance | **Não** |

     > Nota: O pipeline legado em VitePress (`docs/`, `docs/en/`, `docsData.ts`, `sync_docs_portal.py`) foi aposentado conforme `ADR-0020`. Para consultar guias publicados via IA, utilize `/llms.txt`, `/llms-full.txt` ou as tools MCP `list_docs_shelves` / `get_docs_page`.
