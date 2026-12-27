# Fatia: Storage & App `Arquivos` (FileBrowser Quantum + Código `ARQ-XXXX`)

> **Gerenciador nativo de arquivos, pastas hierárquicas, permissões ACL, código curto `ARQ-XXXX` para agentes MCP, editor Markdown integrado e hub polimórfico de anexos com pipeline WebP e Crop.**

---

## 1. Visão Geral do App `Arquivos` (`/arq/*`)

A fatia `storage` (`apps/api/src/slices/storage/` e `apps/web/src/features/storage/`) atua como o **Hub Único Físico e Lógico de Arquivos e Mídias** do SoftForge (`ADR-0008`):
1. **App Dedicado `Arquivos` (`/arq/*` no `AppLauncher`):** Gerenciador completo de documentos e mídias inspirado no **FileBrowser Quantum** e no **Obsidian**, com protagonismo para o espaço privado do usuário (**`Meus Arquivos`**), pastas compartilhadas da equipe (**`Compartilhados`**) e árvore automática de **Anexos de Módulos (`/arq/modulos`)**.
2. **Hub Polimórfico Multi-Origem (`storage_file_module_links` + `<EntityAttachments />`):** Central unificada consumida por `Conversa`/`WhatsApp`, `Tickets`, `Suprimentos`, `Finanças`, `Pessoas`, `Projetos`, `Agêntico › Tarefas` e `Conhecimento` sem duplicar tabelas de upload nem pastas paralelas em `/var/repo/`.

### Navegação Principal do App `Arquivos`
1. **Início (`/arq/inicio`):** Painel de boas-vindas com barra **"Novos Arquivos & Criação Rápida"** (apontando por padrão para `Meus Arquivos` ou qualquer pasta escolhida), card em destaque **"Meus Arquivos"**, 4 cards de resumo de armazenamento por escopo e listagem **"Arquivos Recentes & Novos no Workspace"** (incluindo mídias baixadas/enviadas no `Conversa`).
2. **Meus Arquivos (`/arq/meus-arquivos`):** Espaço 100% privado do usuário logado (`visibility = "private"`) com sub-sidebar estilo Obsidian exibindo a árvore hierárquica de pastas/subpastas pessoais.
3. **Compartilhados (`/arq/compartilhados`):** Diretórios e arquivos compartilhados no workspace (`visibility = "workspace"`) com controle granular de permissões ACL (`viewer`, `editor`, `manager`) por pasta.
4. **Anexos de Módulos (`/arq/modulos`):** Árvore automática de todos os Módulos Instalados no workspace (mesmo com `0` anexos na raiz), com subpastas automáticas no **Conversa** (`Conversas 1:1 › <Contato>` e `Grupos › <Grupo>`), filtro por contexto (`context_group` e `context_id`) e rastreabilidade bidirecional (`target_route`).
5. **Acervo (`/arq/acervo`):** Visão consolidada do acervo corporativo com acesso direto aos diretórios estruturados e status de armazenamento.
6. **Nuvem (`/arq/nuvem`):** Painel `CloudTierSection` de governança local/nuvem (Google Drive 60d), status do `rclone rcd`, política de retenção, offload, sincronização manual e migração de layout.
7. **Links Externos (`/arq/links`):** Gestão de links públicos temporários (`/s/{token}`) com expiração, limite de downloads e revogação imediata.
8. **Lixeira (`/arq/lixeira`):** Arquivos movidos para exclusão lógica (`is_trashed = true`) com restauração em 1 clique ou exclusão permanente.

---

## 1.1 Anexos de Módulos (`/arq/modulos`) & Deduplicação SHA-256 Multi-Origem (`ADR-0008`)

- **Tabela Core `storage_file_module_links` (*Deletion Test* 100% preservado):** Cada ocorrência de um arquivo em um módulo ou conversa grava um vínculo (`module_key`, `context_group`, `context_id`, `context_label`, `target_route`, `external_ref`, `sender_name`, `caption`, `occurred_at`) sem chaves estrangeiras SQL rígidas para fatias opcionais.
- **Deduplicação SHA-256 Intra-Workspace:** Quando a mesma imagem, PDF, vídeo, áudio ou figurinha é encaminhada em múltiplas conversas 1:1 ou grupos do mesmo Workspace, o motor `module_hub.py` reaproveita o mesmo `StoredFile` (`ARQ-XXXX`) e um único arquivo físico em `/var/repo/<dominio>/uploads/ws/<slug>/<mod_slug>/...`, registrando todas as origens em `module_links`.
- **Ingestão em fluxo de arquivos grandes (`v2.0.7`):** `ingest_or_link_module_file(..., source_path=Path)` aceita um arquivo já no disco. Acima de `INLINE_INGEST_MAX_BYTES` (50 MB) o SHA-256 e a cópia são feitos em blocos, fora do event loop, sem carregar o binário na memória (a API tem 1 GB); nesse caso não há miniatura. O limite de tamanho continua valendo (`max_size_mb`).
- **Organização Livre sem Perder Vínculo:** Mover um anexo de módulo para qualquer pasta de `Compartilhados` preserva seus registros em `storage_file_module_links` — o arquivo continua visível no registro original, na conversa e em `/arq/modulos`.
- **Rastreabilidade Bidirecional (`Conversa` ↔ `Arquivos` ↔ `Pessoas`):**
  - Mídias do WhatsApp/Conversa vinculam automaticamente a `Pessoa` correspondente (`/pes`) por `whatsapp_contact_id` ou telefone celular/WhatsApp.
  - O modal de detalhes (`AttachmentModal`) exibe todas as **Origens nos Módulos** com botão **"Abrir na Conversa"** (`/crm/inbox?thread=<id>` ou `/crm/grupos?group=<id>`).
  - Dentro do `Conversa`, cada bolha de mídia exibe o código `ARQ-XXXX` para abrir o estúdio completo (zoom, rotação, recorte WebP, vínculos) e o compositor oferece `StorageFilePickerModal` (**"Escolher de Arquivos"**) para enviar documentos/imagens do repositório sem novo upload.

---

## 2. Código Curto `ARQ-XXXX` para Agentes de IA (MCP + `/var/repo/`)

Cada arquivo armazenado em `stored_files` recebe automaticamente um código curto único e imutável no formato **`ARQ-XXXX`** (ex.: `ARQ-7F3A`, migration `0031_add_code_to_stored_files.py`):

- **Cópia em 1 Clique na UI:** Exibido como pill clicável nos Cards da Grade, coluna dedicada **`Código`** na visualização em Lista, botão `Copiar Código` no `<ActionMenu />`, no Editor de Texto/Markdown e no modal de detalhes (`AttachmentModal`).
- **Resolução Direta no Servidor MCP (`/mcp`):** Quando você informa apenas o código `ARQ-XXXX` no prompt para o **Antigravity (`agy`)** ou **Hermes**, o agente chama `get_storage_file_by_code` (ou passa `code="ARQ-XXXX"` em `read_storage_text_file`, `write_storage_text_file` e `create_storage_share_link`) e recebe instantaneamente:
  - Todos os metadados do arquivo (`id`, `original_name`, `mime_type`, `size_bytes`, `folder_id`, `download_url`);
  - O **caminho físico absoluto no servidor (`host_file_path` em `/var/repo/...`)**, permitindo que agentes no host processem PDFs, planilhas, imagens ou zips diretamente no disco.

---

## 3. Recursos Avançados da Fatia `storage`

- **Ícones Semânticos por MIME Type (`getFileMimeMeta`):** Identificação visual rica por formato (`PDF`, `Excel/XLSX`, `CSV`, `Word/DOCX`, `PowerPoint`, `ZIP/TAR`, `Markdown`, `JSON`, `SQL`, `Python`, `TypeScript/JS`, `HTML/CSS`, `SVG`, `Vídeo`, `Áudio`) com cores semânticas por família tanto na Grade quanto na Tabela.
- **Editor Integrado de Texto, Código e Markdown:** Criação (`+ Novo MD/Texto`) e edição direta no navegador com preview lado a lado e salvamento atômico (`PUT /files/{id}/text`).
- **Compactação em Lote (`.zip`):** Seleção múltipla de arquivos para download imediato de pacote `.zip` ou geração de arquivo `.zip` diretamente na pasta atual (`POST /zip`).
- **Pipeline de Imagens WebP + Recorte Livre (`Crop`):** Extração automática de dimensões (`width × height`), hash `checksum_sha256`, geração de miniatura WebP (`400x400`) e recorte interativo (`Crop`) no Lightbox com cache-busting automático (`?v=<sha256[:8]>`).
- **Configuração do Diretório Físico no Host (`/var/repo/`):** O Drawer de Configurações da fatia exibe e permite configurar o caminho absoluto de armazenamento no servidor (`host_storage_path`).

---

## 4. Principais Endpoints HTTP & Tools MCP

| Método / Tool | Rota / Nome | Descrição |
| :--- | :--- | :--- |
| `GET` | `/api/v1/workspaces/{id}/storage/explorer` | Lista pastas da sub-sidebar, breadcrumbs, resumo de uso e arquivos do escopo (`home`, `personal`, `shared`, `modules`, `trash`) |
| `GET` | `/api/v1/workspaces/{id}/storage/by-code/{code}` | Resolve qualquer arquivo pelo código curto `ARQ-XXXX` (inclui `host_file_path`) |
| `POST` | `/api/v1/workspaces/{id}/storage/upload` | Upload de arquivo/imagem com `folder_id`, `visibility` (`private`/`workspace`) e vínculo polimórfico |
| `POST` | `/api/v1/workspaces/{id}/storage/text-file` | Cria novo arquivo `.md`, `.txt`, `.json` ou código diretamente na pasta |
| `PUT` | `/api/v1/workspaces/{id}/storage/files/{file_id}/text` | Atualiza conteúdo textual de arquivo editável |
| `POST` | `/api/v1/workspaces/{id}/storage/zip` | Compacta múltiplos arquivos selecionados em um `.zip` |
| `MCP` | `get_storage_file_by_code` | Tool MCP para localizar metadados e `host_file_path` a partir do código `ARQ-XXXX` |
| `MCP` | `read_storage_text_file` / `write_storage_text_file` | Lê ou edita arquivos textuais no workspace por `file_id` ou `code` (`ARQ-XXXX`) |
| `GET` | `/api/v1/workspaces/{id}/storage/cloud/status` | Consulta métricas de tiering local/nuvem e saúde do `rclone rcd` |
| `PUT` | `/api/v1/workspaces/{id}/storage/cloud/policy` | Atualiza política de retenção em nuvem (padrão 60 dias) |
| `POST` | `/api/v1/workspaces/{id}/storage/cloud/sync` / `offload` / `migrate-layout` | Dispara sincronização, offload por idade ou migração para layout canônico |
| `POST` | `/api/v1/workspaces/{id}/storage/files/{file_id}/hydrate` | Re-hidrata sob demanda um arquivo `cloud_only` para o disco local |
| `GET/POST` | `/api/arq/files` / `/api/arq/files/by-sha256/{sha256}` | Catálogo M2M do Cofre Central e pre-flight SHA-256 `O(1)` (`Bearer sf_live_...` / `X-API-Key`) |
| `GET/POST` | `/api/arq/files/{code_or_id}/content` / `/sign` / `/s/{token}` | Streaming Range 206 (`?thumb=1`, re-hidratação transparente) e URL assinada temporária HMAC |
| `POST/DELETE` | `/api/arq/files/{code_or_id}/links` | Cria ou remove vínculo N:N de um arquivo do cofre com módulos/entidades |

---

## 5. Tiering Local/Nuvem (Google Drive 60d) & Cofre Central M2M (`/api/arq/*`) — `ADR-0022` (`v1.1.54`)

- **Migração `0099_add_storage_cloud_tiering` e Engine `cloud_tier.py`:** Adiciona metadados de localização (`local`, `dual`, `cloud_only`), retenção e controle de acesso em `stored_files`, permitindo manter arquivos recentes no disco local e descarregar arquivos antigos para o remoto configurado sem quebrar links ou `ARQ-XXXX`.
- **Variáveis de Ambiente (`docker-compose.yml`):** `STORAGE_CLOUD_ENABLED`, `STORAGE_CLOUD_PROVIDER` (`rclone_gdrive`), `STORAGE_CLOUD_RCLONE_RC_URL`, `STORAGE_CLOUD_RCLONE_RC_USER`, `STORAGE_CLOUD_RCLONE_RC_PASS`, `STORAGE_CLOUD_REMOTE_BASE` e `STORAGE_CLOUD_RETENTION_DAYS` (padrão `60`).
- **Envio à nuvem com orçamento de tempo (`v2.0.6`):** `sync_pending_workspace_files(time_budget_s=...)` confirma cada arquivo no banco assim que sobe e para o lote ao esgotar o orçamento. A varredura do worker usa `CLOUD_SYNC_BATCH_LIMIT = 300` por workspace e `CLOUD_SYNC_TIME_BUDGET_S = 240` (abaixo do `job_timeout` de 300 s); arquivos com erro anterior (`cloud_sync_error`) vão para o fim da fila.
- **Re-hidratação Transparente (`ensure_file_local_hydrated`):** Ao acessar o conteúdo de um arquivo `cloud_only` (no Explorer, no Cofre M2M `/api/arq/*` ou nas mídias públicas do Carroz), o backend restaura automaticamente o binário para o cache local em `/var/repo/` antes do streaming.
- **API M2M do Cofre Central (`vault_api.py` em `/api/arq/*` e `/api/v1/arq/*`):** Autenticação por `Authorization: Bearer sf_live_...` ou `X-API-Key: sf_live_...`, upload deduplicado (multipart ou base64), pre-flight por SHA-256, streaming `HTTP Range 206` com `ETag`, assinatura temporária HMAC (`/api/arq/s/{token}`) e vínculos N:N independentes entre sistemas.
