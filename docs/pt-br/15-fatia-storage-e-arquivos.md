# Fatia: Storage & App `Arquivos` (FileBrowser Quantum + Código `ARQ-XXXX`)

> **Gerenciador nativo de arquivos, pastas hierárquicas, permissões ACL, código curto `ARQ-XXXX` para agentes MCP, editor Markdown integrado e hub polimórfico de anexos com pipeline WebP e Crop.**

---

## 1. Visão Geral do App `Arquivos` (`/app/arquivos/*`)

A fatia `storage` (`apps/api/src/slices/storage/` e `apps/web/src/features/storage/`) atua em duas frentes complementares no SoftForge:
1. **App Dedicado `Arquivos` (`/app/arquivos/*` no `AppLauncher`):** Gerenciador completo de documentos e mídias inspirado no **FileBrowser Quantum** e no **Obsidian**, com protagonismo para o espaço privado do usuário (**`Meus Arquivos`**) e pastas compartilhadas da equipe (**`Compartilhados`**).
2. **Hub Polimórfico de Anexos (`<EntityAttachments />`):** Central unificada consumida por qualquer módulo (`projects`, `dev_tasks`, `tickets`, `suprimentos`, `financas`, `whatsapp`, `knowledge`) sem duplicar tabelas de upload.

### Navegação Principal do App `Arquivos`
1. **Início (`/app/arquivos/inicio`):** Painel de boas-vindas com barra **"Novos Arquivos & Criação Rápida"** (apontando por padrão para `Meus Arquivos` ou qualquer pasta escolhida), card em destaque **"Meus Arquivos"** (acesso direto às pastas pessoais e arquivos pessoais recentes), 4 cards de resumo de armazenamento por escopo e listagem **"Arquivos Recentes & Novos no Workspace"** com filtro por tipo de mídia.
2. **Meus Arquivos (`/app/arquivos/meus-arquivos`):** Espaço 100% privado do usuário logado (`visibility = "private"`) com sub-sidebar estilo Obsidian exibindo a árvore hierárquica de pastas/subpastas pessoais.
3. **Compartilhados (`/app/arquivos/compartilhados`):** Diretórios e arquivos compartilhados no workspace (`visibility = "workspace"`) com controle granular de permissões ACL (`viewer`, `editor`, `manager`) por pasta.
4. **Anexos de Módulos (`/app/arquivos/modulos`):** Visão consolidada dos arquivos anexados a tarefas, projetos, chamados e operações de módulos.
5. **Links Externos (`/app/arquivos/links`):** Gestão de links públicos temporários (`/s/{token}`) com expiração, limite de downloads e revogação imediata.
6. **Lixeira (`/app/arquivos/lixeira`):** Arquivos movidos para exclusão lógica (`is_trashed = true`) com restauração em 1 clique ou exclusão permanente.

---

## 2. Código Curto `ARQ-XXXX` para Agentes de IA (MCP + `/var/repo/`)

Cada arquivo armazenado em `stored_files` recebe automaticamente um código curto único e imutável no formato **`ARQ-XXXX`** (ex.: `ARQ-7F3A`, migration `0031_add_code_to_stored_files.py`):

- **Cópia em 1 Clique na UI:** Exibido como pill clicável nos Cards da Grade, coluna dedicada **`Código`** na visualização em Lista, botão `Copiar Código` no `<ActionMenu />`, no Editor de Texto/Markdown e no modal de detalhes (`AttachmentModal`).
- **Resolução Direta no Servidor MCP (`/mcp`):** Quando você informa apenas o código `ARQ-XXXX` no prompt para o **Antigravity (`agy`)** ou **Hermes**, o agente chama `get_storage_file_by_code` (ou passa `code="ARQ-XXXX"` em `read_storage_text_file`, `write_storage_text_file` e `create_storage_share_link`) e recebe instantaneamente:
  - Todos os metadados do arquivo (`id`, `original_name`, `mime_type`, `size_bytes`, `folder_id`, `download_url`);
  - O **caminho físico absoluto no servidor `agy1` (`host_file_path` em `/var/repo/...`)**, permitindo que agentes no host processem PDFs, planilhas, imagens ou zips diretamente no disco.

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
