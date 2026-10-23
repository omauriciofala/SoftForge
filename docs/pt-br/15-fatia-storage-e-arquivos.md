# Fatia: Storage & Hub Central de Anexos, Documentos e Mídias

> **Hub unificado e multi-módulo para gestão de anexos, imagens, miniaturas WebP, colagem `Ctrl+V` e edição/recorte (`Crop`) com isolamento multi-tenant.**

---

## 1. Visão Geral da Fatia

A fatia `storage` (`apps/api/src/slices/storage/` e `apps/web/src/features/storage/`) é a **Central Unificada de Anexos e Mídias** do SoftForge. Nenhum módulo de negócio (`projects`, `dev_tasks`, `whatsapp`, `knowledge` ou `app_slices` de produtos) cria tabelas próprias de anexos: todos consomem o slice `storage` via API e pelo componente React plugável `<EntityAttachments />`:

- **Vínculo Polimórfico Multi-Módulo:** Cada registro em `stored_files` suporta `entity_type` (ex.: `project`, `dev_task`, `whatsapp`, `knowledge`, `general`), `entity_id`, `category` (ex.: `evidencia`, `documento`, `contrato`, `relatorio`), `description`, `tags` (JSON) e `metadata_json` (JSON).
- **Pipeline Automático de Imagens:** Ao receber imagens (`PNG`, `JPEG`, `WebP`, `GIF`), o backend calcula o hash `checksum_sha256`, extrai as dimensões reais (`width` × `height`) e gera automaticamente uma miniatura otimizada em **WebP** (`thumbnail_url` em `/api/v1/storage/files/{id}/thumbnail`).
- **Recorte (`Crop`) e Rotação com Cache-Busting:** O endpoint `PUT /api/v1/workspaces/{workspace_id}/storage/files/{file_id}/content` substitui atomicamente os bytes de uma imagem editada/recortada, regenera a miniatura WebP, recalcula `checksum_sha256` e atualiza `download_url` / `thumbnail_url` com `?v=<sha256[:8]>`.
- **Kit Completo de UI/UX (`AttachmentModal` + `<EntityAttachments />` + `StorageView`):**
  - Colagem direta da área de transferência via **`Ctrl + V`**, *Drag & Drop* e fila de múltiplos arquivos.
  - Visualizador Lightbox com exibição 100% inteira (`object-contain`), Zoom, Rotação e **Ferramenta de Recorte Livre (`Crop`)** com alças redimensionáveis em alta resolução (`<canvas>`).
  - Fluxo contínuo **"+ Salvar e Continuar"** (mantendo módulo/categoria preenchidos para colar o próximo anexo com `Ctrl+V`) e **"Salvar e Fechar"**.
- **Isolamento Multi-Tenant & Acesso Público Real:** Arquivos de workspace exigem permissão RBAC (`Viewer` para leitura, `Member` para upload/edição/exclusão), enquanto arquivos marcados com `is_public=True` (como avatares) são servidos sem exigir cabeçalho ou cookie de autenticação.

---

## 2. Diagrama de Fluxo de Upload, Processamento de Imagem e Crop

```mermaid
sequenceDiagram
    autonumber
    actor Cliente as Usuário / Módulo Consumidor
    participant UI as AttachmentModal / <EntityAttachments />
    participant API as API Storage (FastAPI)
    participant Img as Image Pipeline (Pillow / WebP)
    participant Disk as Storage (/var/repo/uploads ou S3)
    participant DB as PostgreSQL (stored_files)

    Cliente->>UI: Cola imagem (Ctrl+V) ou arrasta arquivo
    UI->>API: POST /workspaces/{id}/storage/upload (file + entity_type + entity_id + category)
    API->>Img: Extrai (width, height), SHA-256 e gera miniatura WebP (400x400)
    API->>Disk: Persiste original + _thumb.webp
    API->>DB: Grava StoredFile com vínculo polimórfico
    API-->>UI: HTTP 201 Created (download_url + thumbnail_url + width/height)

    Note over Cliente,DB: Edição / Recorte (Crop) posterior
    Cliente->>UI: Ajusta caixa de Crop no Lightbox e clica em Salvar
    UI->>API: PUT /workspaces/{id}/storage/files/{file_id}/content
    API->>Img: Recalcula dimensões, novo SHA-256 e regenera miniatura WebP
    API-->>UI: HTTP 200 OK (URLs com cache-buster ?v=novo_hash)
```

---

## 3. Endpoints da Fatia

| Método | Rota | Descrição | Permissão Mínima |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/storage/upload` | Upload de arquivo/imagem com vínculo polimórfico (`entity_type`, `entity_id`, `category`, `tags`) | `Member` |
| `GET` | `/api/v1/workspaces/{workspace_id}/storage/files` | Lista e filtra arquivos por `entity_type`, `entity_id`, `category`, `media_group` e `search` | `Viewer` |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}` | Atualiza metadados, classificação, descrição, tags e visibilidade | `Member` |
| `PUT` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}/content` | Substitui o conteúdo binário (pós-Crop ou Rotação) regenerando miniatura e SHA-256 | `Member` |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}` | Exclui arquivo físico, miniatura WebP e registro no banco | `Member` |
| `GET` | `/api/v1/storage/files/{file_id}/download` | Faz download/streaming do arquivo original | `Público / Autenticado` |
| `GET` | `/api/v1/storage/files/{file_id}/thumbnail` | Faz streaming da miniatura WebP da imagem | `Público / Autenticado` |
| `POST` | `/api/v1/users/me/avatar` | Atualiza a foto de perfil do usuário logado | `Autenticado` |

---

## 4. Como Consumir nos Demais Módulos (Widget `<EntityAttachments />`)

Qualquer tela de módulo no frontend (`apps/web/src/features/<modulo>/`) pode incorporar a galeria e o modal de anexos em uma única linha:

```tsx
import { EntityAttachments } from "@/features/storage/EntityAttachments";

<EntityAttachments
  entityType="project"
  entityId={project.id}
  defaultCategory="evidencia"
  title="Anexos & Evidências do Projeto"
/>
```

---

## 5. Validação Automática & Testes

A fatia conta com cobertura de integração completa em `test_storage_slice.py`:
1. **Upload, Checksum SHA-256 e Integridade de Bytes.**
2. **Vínculo Polimórfico (`entity_type` + `entity_id`), Filtros e Edição `PATCH`.**
3. **Pipeline de Imagem (`width` × `height`), Miniatura WebP (`/thumbnail`) e Substituição Pós-Crop (`PUT .../content`).**
4. **Isolamento Multi-Tenant (HTTP 403 Forbidden entre workspaces) e Acesso Público Anônimo Real.**
