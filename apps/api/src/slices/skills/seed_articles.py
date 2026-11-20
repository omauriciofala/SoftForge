"""Seed idempotente da trilha inicial de documentação do Antigravity CLI no Blog da Vitrine."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.slices.skills.models import AgentSkill, SkillCatalog
from src.slices.skills.service import upsert_article_by_slug
from src.slices.workspaces.models import Workspace

DEFAULT_ANTIGRAVITY_CLI_ARTICLES: tuple[dict[str, Any], ...] = (
    {
        "slug": "como-conectar-skills-hub-mcp-antigravity-cli",
        "title": "Como Conectar o Skills Hub no Antigravity CLI via MCP",
        "summary": (
            "Configure o endpoint Streamable HTTP no ~/.gemini/config/mcp_config.json para "
            "buscar e carregar skills públicas ou privadas direto no terminal agy."
        ),
        "tags": ["antigravity-cli", "mcp", "configuracao"],
        "is_published": True,
        "is_featured": True,
        "content_md": """# Como Conectar o Skills Hub no Antigravity CLI via MCP

O **Antigravity CLI (`agy`)** suporta servidores **Model Context Protocol (MCP)** usando transporte **Streamable HTTP** (`2025-03-26`). Ao conectar o Skills Hub no seu arquivo global de configuração, o agente passa a descobrir e ler pacotes `SKILL.md` sob demanda sem precisar baixar nada manualmente.

## 1. Onde fica a configuração MCP

No Antigravity, servidores MCP globais (válidos para todas as sessões e projetos da máquina) são declarados em:

```text
~/.gemini/config/mcp_config.json
```

> Também é possível empacotar configurações MCP dentro de plugins em `plugins/<nome_do_plugin>/mcp_config.json`.

## 2. Conectando ao catálogo público (`/mcp`)

Adicione o servidor usando o campo `url` apontando para o endpoint Streamable HTTP público da Vitrine (`https://skills.redepronta.com/mcp` ou o slug de um catálogo público específico em `/mcp/<slug>`):

```json
{
  "mcpServers": {
    "skills-hub": {
      "url": "https://skills.redepronta.com/mcp"
    }
  }
}
```

> Nota: a chave legada `"serverUrl"` também é aceita pelo Antigravity para endpoints Streamable HTTP, mas `"url"` é o formato padrão recomendado. O transporte legado HTTP+SSE (`2024-11-05`) não é utilizado aqui — aponte sempre para `/mcp`.

## 3. Conectando a um catálogo privado (`/mcp/<slug>`)

Para catálogos privados da sua equipe ou workspace, gere uma chave de API em **Chaves de API** (`/chaves`) com escopo `read` (ou `write` caso o agente também vá publicar skills) e envie o cabeçalho `X-API-Key`:

```json
{
  "mcpServers": {
    "skills-devops": {
      "url": "https://skills.redepronta.com/mcp/devops",
      "headers": {
        "X-API-Key": "sf_live_sua_chave_aqui"
      }
    }
  }
}
```

## 4. Superfícies expostas ao agente

Assim que você abrir uma sessão com `agy`, o Language Server descobre automaticamente as ferramentas, recursos e prompts do catálogo conectado:

| Superfície | O que fica disponível | Uso típico |
| :--- | :--- | :--- |
| **Tools** | `search_skills`, `get_skill`, `get_skill_file`, `download_skill` | Buscar por intenção/palavra-chave e ler `SKILL.md` ou `references/*.md` |
| **Resources** | `skill://<slug>/SKILL.md`, `skill://<slug>/<caminho>` | Leitura direta de arquivos específicos da skill |
| **Prompts** | `/<slug>` | Atalho rápido para aplicar uma skill passando `task` opcional |

## 5. Como validar no terminal

1. Salve `~/.gemini/config/mcp_config.json`.
2. Inicie o CLI executando `agy` no diretório do seu projeto.
3. Peça ao agente: *"Liste ou pesquise no skills-hub uma skill relacionada à sua tarefa atual"*.
4. Confira se a chamada `search_skills` retorna os resultados do catálogo sem erros de autenticação.
""",
    },
    {
        "slug": "como-instalar-pacotes-skill-md-localmente-antigravity-cli",
        "title": "Instalação Local de Skills (.zip) e Manifesto skills.json no Antigravity CLI",
        "summary": (
            "Aprenda onde extrair pacotes .zip baixados da Vitrine (.agents/skills e ~/.gemini/config/skills), "
            "como compartilhar via skills.json e qual a ordem de precedência."
        ),
        "tags": ["antigravity-cli", "skills-json", "instalacao"],
        "is_published": True,
        "is_featured": True,
        "content_md": """# Instalação Local de Skills (.zip) e Manifesto `skills.json` no Antigravity CLI

Além do acesso remoto via MCP, qualquer skill da Vitrine pode ser baixada como pacote `.zip` e instalada diretamente no sistema de arquivos. Isso é ideal para **versionar playbooks junto com o código no Git** ou manter ferramentas pessoais disponíveis offline.

## 1. Estrutura padrão de uma skill

Cada pacote `.zip` baixado na Vitrine já segue a estrutura esperada pelo Antigravity:

```text
<slug-da-skill>/
├── SKILL.md          # Obrigatório: instruções + frontmatter YAML
├── scripts/          # Opcional: scripts executáveis auxiliares
├── examples/         # Opcional: exemplos de referência
├── resources/        # Opcional: templates e assets adicionais
└── references/       # Opcional: manuais extensos sob demanda
```

## 2. Onde extrair o pacote `.zip`

Escolha o diretório conforme o escopo desejado:

### A) Por projeto (versionado no repositório)

Extraia a pasta da skill dentro de `.agents/skills/` na raiz do projeto (ou em subdiretórios até a raiz do `.git`):

```bash
unzip minha-skill.zip -d .agents/skills/
```

O Antigravity percorre os diretórios do diretório de trabalho atual (`CWD`) até a raiz do repositório procurando pastas `.agents/` (ou `.agent/`, `_agents/`, `_agent/`).

### B) Global na máquina (todos os projetos)

Para ter a skill sempre disponível em qualquer repositório que você abrir com `agy`:

```bash
mkdir -p ~/.gemini/config/skills
unzip minha-skill.zip -d ~/.gemini/config/skills/
```

## 3. Compartilhando pastas externas com `skills.json`

Se as skills do seu time ficam em outro diretório (por exemplo `tools/agents/skills/`), declare um manifesto `.agents/skills.json` no projeto (ou `~/.gemini/config/skills.json` globalmente):

```json
{
  "inherits": [
    {
      "path": "~/shared-team/skills.json",
      "include_only": ["deploy-docker", "code-review"],
      "exclude": ["deprecated-.*"]
    }
  ],
  "entries": [
    {
      "path": "tools/agents/skills",
      "exclude": ["experimental-.*"]
    },
    {
      "path": "~/personal-skills"
    }
  ]
}
```

Regras importantes do `skills.json`:
- Cada diretório listado em `entries` é escaneado **um nível abaixo** (`<path>/<skill>/SKILL.md`).
- Caminhos iniciados por `/` são absolutos; caminhos com `~/` são relativos ao usuário; demais caminhos são relativos ao diretório `.agents` ou à raiz do workspace.
- `include_only` e `exclude` aceitam padrões para filtrar pastas pelo nome.

## 4. Ordem de precedência quando há nomes iguais

Se duas skills possuírem o mesmo `name`, a de maior prioridade vence (da maior para a menor):

1. **Workspace do Projeto:** descoberta hierárquica subindo do `CWD` até a raiz do repositório.
2. **Configurações Declaradas no Workspace:** itens listados em `skills.json` ou `plugins.json` do projeto.
3. **Descoberta Global:** pastas em `~/.gemini/config/`.
4. **Built-in:** skills nativas empacotadas no Antigravity CLI.
5. **Configurações Globais Declaradas:** entradas declaradas em arquivos JSON globais.
""",
    },
    {
        "slug": "como-usar-e-criar-skills-eficientes-no-agy-cli",
        "title": "Como Usar e Criar Skills Eficientes no Antigravity CLI (agy)",
        "summary": (
            "Entenda o carregamento progressivo (Progressive Disclosure), como escrever descrições "
            "que disparam no momento certo e como organizar scripts e referências."
        ),
        "tags": ["antigravity-cli", "progressive-disclosure", "boas-praticas"],
        "is_published": True,
        "is_featured": True,
        "content_md": """# Como Usar e Criar Skills Eficientes no Antigravity CLI (`agy`)

Uma **Skill** funciona como um runbook modular e reutilizável para o agente. Em vez de inflar `AGENTS.md` ou repetir prompts longos em toda sessão, você encapsula procedimentos, scripts e referências em pacotes enxutos.

## 1. Como funciona o *Progressive Disclosure*

Para não desperdiçar a janela de contexto do modelo, o Antigravity aplica carregamento progressivo em **3 etapas**:

1. **Descoberta inicial:** ao abrir o `agy`, apenas os campos `name` e `description` do frontmatter YAML de cada `SKILL.md` entram no contexto.
2. **Ativação sob demanda:** quando seu pedido corresponde ao `description`, o agente lê o arquivo `SKILL.md` completo (ou chama `get_skill` via MCP).
3. **Apoio pontual:** arquivos dentro de `references/`, `examples/` e `scripts/` só são lidos ou executados quando a tarefa realmente precisa deles.

## 2. Anatomia de um `SKILL.md` bem escrito

Todo `SKILL.md` começa com um bloco YAML frontmatter obrigatório contendo `name` e `description`:

```markdown
---
name: deploy-docker-swarm
description: >-
  Use esta skill quando o usuário pedir para publicar, diagnosticar ou
  atualizar stacks Docker Swarm e verificar serviços no servidor.
---

# Deploy Docker Swarm

## Passos
1. Verifique os serviços ativos com `docker service ls`.
2. Execute o script de pré-checagem: [check.sh](./scripts/check.sh).
3. Consulte os detalhes de rollback em [references/rollback.md](./references/rollback.md).
```

### Regras de ouro na redação

- **`name`:** curto, minúsculo e em `kebab-case` (ex.: `deploy-docker-swarm`).
- **`description` (o campo mais crítico):** escreva na **3ª pessoa** deixando explícito **o que** a skill faz e **quando** o agente deve ativá-la.
- **Mantenha o `SKILL.md` enxuto:** mova manuais longos, tabelas extensas ou contratos de API para `references/` e vincule com links relativos.
- **Encapsule comandos repetitivos em `scripts/`:** evite colar blocos enormes de shell no Markdown; forneça scripts testáveis.
- **Inclua critérios de verificação:** sempre termine com comandos objetivos para o agente confirmar que a execução deu certo.

## 3. Usando Skills na prática dentro do `agy`

- Inicie o terminal com `agy` dentro do seu repositório.
- Descreva a intenção naturalmente (ex.: *"Faça o audit de segurança da nova rota seguindo nossos padrões"*); o agente ativa a skill correspondente automaticamente.
- Caso queira forçar uma skill específica via catálogo MCP conectado, invoque o prompt `/<slug>` ou peça explicitamente para ler `get_skill("<slug>")`.
- Para gerenciar a CLI, lembre-se dos atalhos básicos: `agy --help` lista opções de linha de comando, `/help` exibe comandos slash na TUI, `~/.gemini/antigravity-cli/settings.json` guarda preferências da CLI e `Ctrl+D Ctrl+D` (ou `/exit`) encerra a sessão.
""",
    },
)


async def _resolve_target_workspace_id(session: AsyncSession) -> uuid.UUID | None:
    """Identifica o workspace principal que hospeda a Vitrine de Skills."""
    # 1. Prioriza o workspace dono do catálogo público padrão
    pub_cat_ws = (
        await session.execute(
            select(SkillCatalog.workspace_id)
            .where(SkillCatalog.is_public.is_(True), SkillCatalog.is_active.is_(True))
            .order_by(SkillCatalog.is_default.desc(), SkillCatalog.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if pub_cat_ws is not None:
        return pub_cat_ws

    # 2. Fallback: workspace com mais skills públicas cadastradas
    skill_ws = (
        await session.execute(
            select(AgentSkill.workspace_id)
            .where(AgentSkill.is_public.is_(True), AgentSkill.is_active.is_(True))
            .group_by(AgentSkill.workspace_id)
            .order_by(func.count(AgentSkill.id).desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if skill_ws is not None:
        return skill_ws

    # 3. Último fallback: primeiro workspace existente
    return (
        await session.execute(select(Workspace.id).order_by(Workspace.created_at.asc()).limit(1))
    ).scalar_one_or_none()


async def seed_antigravity_cli_articles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[dict[str, str]]:
    """Cria ou atualiza de forma idempotente os 3 artigos iniciais do Antigravity CLI."""
    results: list[dict[str, str]] = []
    for item in DEFAULT_ANTIGRAVITY_CLI_ARTICLES:
        article, action = await upsert_article_by_slug(
            session,
            workspace_id,
            slug=item["slug"],
            title=item["title"],
            summary=item["summary"],
            content_md=item["content_md"],
            tags=list(item["tags"]),
            is_published=bool(item["is_published"]),
            is_featured=bool(item["is_featured"]),
        )
        results.append({"slug": article.slug, "action": action})
    return results


async def _main() -> None:
    async with AsyncSessionLocal() as session:
        ws_id = await _resolve_target_workspace_id(session)
        if ws_id is None:
            print("Nenhum workspace encontrado para seed de artigos do Blog de Skills.")
            return
        results = await seed_antigravity_cli_articles(session, ws_id)
        for row in results:
            print(f"[{row['action']}] {row['slug']} (workspace={ws_id})")


if __name__ == "__main__":
    asyncio.run(_main())
