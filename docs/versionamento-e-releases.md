# Política de Versionamento & Releases

> **Governança SemVer, Ciclo de Vida e Publicação no SoftForge**  
> *Semantic Versioning 2.0.0 • Branch única • Monorepo Unificado*

---

## 1. Visão Geral e Filosofia

O **SoftForge** foi concebido para ser utilizado tanto por desenvolvedores humanos quanto por **Agentes Autônomos de IA** que geram produtos de produção.

O repositório tem uma única branch, a `master`. O desenvolvimento chega a ela por pull request e a produção é sempre uma tag:

```mermaid
flowchart LR
    PR["Pull request<br/>(testes verdes)"] -->|Homologado e aceito| Master["Branch master"]
    Master -->|sf-atualiza-prod| Tag["Tag vigente<br/>(vX.Y)"]
    Tag --> Prod["Produção"]
    Tag -->|Distribui| Downstream["Projetos & Aplicações Derivadas"]
```

1. **Branch `master`:**  
   Recusa push direto. Toda mudança entra por pull request, com os testes `api` e `web` verdes, e só o mantenedor aceita.
2. **Tag vigente (`vX.Y`):**  
   Cada tag tem uma GitHub Release. A cada publicação, a tag vigente avança para o commit homologado e a versão interna (`APP_VERSION`) sobe um patch: `v2.0.1`, `v2.0.2`. Uma tag nova (`v2.1`) é criada à mão e reinicia a contagem em `v2.1.1`.
3. **Versão Única Global (Monorepo):**  
   A API (`apps/api`), o Frontend (`apps/web`), o catálogo de Temas (`themes/`), as Skills de IA e a documentação avançam sempre sob o mesmo número de versão.

---

## 2. Estrutura SemVer 2.0.0 (`MAJOR.MINOR.PATCH`)

```text
       v 1 . 2 . 4
         │   │   │
         │   │   └── PATCH: Correções de bugs, segurança e docs (sem alterar APIs)
         │   └────── MINOR: Novas fatias verticais, novos temas, rotas retrocompatíveis
         └────────── MAJOR: Quebras de contrato, remoção de rotas, migrações destrutivas
```

### 1. MAJOR (`vX.0.0`)
- **Quando ocorre:** Qualquer modificação que quebre compatibilidade com contratos anteriores.
- **Exemplos no SoftForge:**
  - Remoção ou alteração drástica de campos em schemas OpenAPI sem retrocompatibilidade.
  - Modificações destrutivas no banco de dados (exclusão ou renomeação de colunas/tabelas).
  - Alterações incompatíveis na especificação `softforge-theme.json` ou nos tokens CSS universais (`--sf-*`).
- **Política de Transição:** As mudanças são lançadas diretamente no MAJOR, exigindo:
  1. Migração Alembic reversível.
  2. Guia de migração passo a passo nas notas da release.

### 2. MINOR (`v1.X.0`)
- **Quando ocorre:** Novos recursos e fatias verticais adicionados de forma 100% retrocompatível.
- **Exemplos no SoftForge:**
  - Adição de uma nova fatia vertical em `apps/api/src/slices/` (ex: `crm`, `billing`, `storage`).
  - Novos endpoints HTTP ou novos campos opcionais em schemas existentes.
  - Migrações de banco aditivas (novas tabelas ou novas colunas com valores padrão).
  - Novos temas disponibilizados no catálogo `themes/`.
  - Novas skills ou regras no diretório `.agents/skills/`.

### 3. PATCH (`v1.0.X`)
- **Quando ocorre:** Correções de bugs, segurança, documentação ou melhorias internas de performance.
- **Exemplos no SoftForge:**
  - Correção de falha de validação ou cálculo em `service.py`.
  - Ajuste de responsividade ou visual em componentes do `apps/web`.
  - Atualização de dependências com vulnerabilidades (CVEs).
  - Ajustes editoriais e correção de links na documentação.

---

## 3. Publicação em produção (`sf-atualiza-prod.sh`)

O script `scripts/sf-atualiza-prod.sh` publica o que está na `master` do GitHub, sem ler pasta de desenvolvimento. Use `--dry-run` para simular.

1. **Conferência:** iguala a cópia de publicação à `master` e verifica se a produção está sem alterações locais.
2. **Diferenças:** compara a produção com a `master` e só publica o que mudou.
3. **Publicação:** avança a tag vigente e a GitHub Release, faz checkout da tag na produção, grava `APP_VERSION`, recria `api`, `worker` e `whatsapp-gateway` sem recriar os serviços de dados, aplica `alembic upgrade heads` e valida `GET /health`.
4. **Registro:** conclui as tarefas homologadas.

Este site acompanha a tag: mostra o que está em produção, não o que está em desenvolvimento.

---

## 4. Como Manter Seu Projeto Atualizado com o SoftForge

Para aplicações desenvolvidas com o SoftForge que desejam receber melhorias do framework upstream:

```bash
# Adicionar o repositório oficial como upstream (caso tenha feito fork):
git remote add upstream https://github.com/omauriciofala/SoftForge.git

# Buscar novas releases e tags:
git fetch upstream --tags

# Atualizar fatias ou o core para a última versão estável:
git merge v2.0
```

Se houver novas migrações de banco de dados, execute o validador:
```bash
python tools/scripts/migrate.py upgrade
python tools/scripts/verify.py
```

---

## 5. Versão em Runtime (`/health`, OpenAPI e Pipeline de Release)

Para que o endpoint público `GET /health`, a especificação OpenAPI (`FastAPI(version=...)`) e o log de inicialização reflitam sempre a release efetivamente implantada sem exigir edição manual de código, `apps/api/src/config.py` resolve `settings.VERSION` na seguinte ordem determinística:

1. **`APP_VERSION`** — variável de ambiente preferencial injetada pelo pipeline de release e propagada via `x-app-env` no `docker-compose.yml`;
2. **`VERSION`** — fallback compatível com variáveis de ambiente legadas;
3. **`[project].version` em `apps/api/pyproject.toml`** (ou `importlib.metadata.version("softforge-api")`);
4. **`"1.0.0"`** — fallback final garantido caso o manifesto não esteja acessível.

Valores com prefixo `v`/`V` seguido de dígito (como `v1.1.24`) são normalizados automaticamente para SemVer puro (`1.1.24`), preservando rótulos não numéricos (`dev`).

Na publicação, grave `APP_VERSION=<versão>` no `.env.prod` antes de subir os containers e confira se `GET /health` responde com a versão publicada.
