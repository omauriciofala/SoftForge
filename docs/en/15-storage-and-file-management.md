# Slice: Storage & Multi-Module Attachment and Media Hub

> **Unified multi-module hub for attachments, documents, images, WebP thumbnails, `Ctrl+V` clipboard paste, and interactive image crop/rotation with multi-tenant isolation.**

---

## 1. Slice Overview (`/arq/*` & `ADR-0008`)

The `storage` slice (`apps/api/src/slices/storage/` and `apps/web/src/features/storage/`) is SoftForge's **Single Physical and Logical File & Media Hub** (`ADR-0008`). Business modules (`conversa`/`whatsapp`, `tickets`, `suprimentos`, `financas`, `pessoas`, `projects`, `dev_tasks`, `knowledge`) never create custom attachment tables or parallel media folders; instead, they store and link assets directly in `stored_files` + `storage_file_module_links`:

- **Module Attachments Hub (`/arq/modulos`) & SHA-256 Multi-Origin Deduplication:** Identical media forwarded across multiple 1:1 chats, groups, or records within a Workspace reuses a single `StoredFile` (`ARQ-XXXX`) and a single physical binary under `/var/repo/<domain>/uploads/ws/<slug>/<mod_slug>/...`, recording every occurrence in `storage_file_module_links` (zero hard SQL FKs to optional add-on slices, preserving the *Deletion Test*).
- **Automatic Module Tree & Conversa Subfolders:** `/arq/modulos` displays all installed Workspace modules in the root grid and `StorageTreeSidebar`, with automatic drill-down inside **Conversa** (`Conversas 1:1 › <Contact>` and `Grupos › <Group>`), auto-linking matching `Pessoas` (`/pes`) records by WhatsApp/mobile phone, and preserving module links even when files are organized into `Shared` folders.
- **Polymorphic Multi-Module Binding:** Every `stored_files` record supports `code` (`ARQ-XXXX`), `entity_type`, `entity_id`, `category`, `description`, `tags` (JSON), `metadata_json` (JSON), and `module_links`.
- **Automated Image Pipeline:** When uploading images (`PNG`, `JPEG`, `WebP`, `GIF`), the backend computes the `checksum_sha256` hash, extracts real pixel dimensions (`width` × `height`), and automatically generates an optimized **WebP thumbnail** (`thumbnail_url` at `/api/v1/storage/files/{id}/thumbnail`).
- **Crop & Rotation Replacement with Cache-Busting:** The `PUT /api/v1/workspaces/{workspace_id}/storage/files/{file_id}/content` endpoint atomically replaces edited/cropped image bytes, regenerates the WebP thumbnail, recomputes `checksum_sha256`, and updates `download_url` / `thumbnail_url` with `?v=<sha256[:8]>`.
- **Complete UI/UX Kit (`AttachmentModal` + `<EntityAttachments />` + `StorageFilePickerModal` + `StorageView`):**
  - Direct clipboard paste via **`Ctrl + V`**, Drag & Drop, multi-file queue, and **"Choose from Files"** (`StorageFilePickerModal`) inside `Conversa`.
  - Full-bleed Lightbox viewer (`object-contain`), Zoom, Rotation, **Interactive Free Crop**, and **"Open in Conversa"** deep-links.
- **Multi-Tenant Isolation & True Public Access:** Workspace files enforce RBAC (`Viewer` for read, `Member` for write/delete), while `is_public=True` assets (such as user avatars) are served to unauthenticated browsers without requiring cookies or headers.

---

## 2. Upload, Image Processing & Crop Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Client as User / Consumer Module
    participant UI as AttachmentModal / <EntityAttachments />
    participant API as Storage API (FastAPI)
    participant Img as Image Pipeline (Pillow / WebP)
    participant Disk as Storage (/var/repo/uploads or S3)
    participant DB as PostgreSQL (stored_files)

    Client->>UI: Pastes image (Ctrl+V) or drops file
    UI->>API: POST /workspaces/{id}/storage/upload (file + entity_type + entity_id + category)
    API->>Img: Extract (width, height), SHA-256 & generate WebP thumbnail (400x400)
    API->>Disk: Write original + _thumb.webp
    API->>DB: Save StoredFile with polymorphic binding
    API-->>UI: HTTP 201 Created (download_url + thumbnail_url + width/height)

    Note over Client,DB: Subsequent Crop / Rotation edit
    Client->>UI: Adjusts Crop box in Lightbox and clicks Save
    UI->>API: PUT /workspaces/{id}/storage/files/{file_id}/content
    API->>Img: Recompute dimensions, new SHA-256 & regenerate WebP thumbnail
    API-->>UI: HTTP 200 OK (URLs with cache-buster ?v=new_hash)
```

---

## 3. Slice Endpoints

| Method | Route | Description | Minimum Role |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/storage/upload` | Uploads a file/image with polymorphic binding (`entity_type`, `entity_id`, `category`, `tags`) | `Member` |
| `GET` | `/api/v1/workspaces/{workspace_id}/storage/files` | Lists and filters files by `entity_type`, `entity_id`, `category`, `media_group`, and `search` | `Viewer` |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}` | Updates metadata, classification, description, tags, and visibility | `Member` |
| `PUT` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}/content` | Replaces binary content (post-Crop or Rotation) regenerating thumbnail and SHA-256 | `Member` |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/storage/files/{file_id}` | Deletes physical file, WebP thumbnail, and database record | `Member` |
| `GET` | `/api/v1/storage/files/{file_id}/download` | Downloads or streams the original file | `Public / Authenticated` |
| `GET` | `/api/v1/storage/files/{file_id}/thumbnail` | Streams the WebP thumbnail for an image | `Public / Authenticated` |
| `POST` | `/api/v1/users/me/avatar` | Updates the authenticated user's profile avatar | `Authenticated` |

---

## 4. Consuming in Other Modules (`<EntityAttachments />` Widget)

Any module view in `apps/web/src/features/<module>/` can embed the attachment gallery and `Ctrl+V`/Crop modal in a single line:

```tsx
import { EntityAttachments } from "@/features/storage/EntityAttachments";

<EntityAttachments
  entityType="project"
  entityId={project.id}
  defaultCategory="evidencia"
  title="Project Attachments & Evidence"
/>
```

---

## 5. Automated Verification & Testing

The slice is verified with comprehensive Pytest coverage (`test_storage_slice.py`):
1. **Upload, SHA-256 Checksum & Byte Parity.**
2. **Polymorphic Binding (`entity_type` + `entity_id`), Filtering & `PATCH` Updates.**
3. **Image Pipeline (`width` × `height`), WebP Thumbnail (`/thumbnail`) & Post-Crop Content Replacement (`PUT .../content`).**
4. **Tenant Isolation (HTTP 403 Forbidden across workspaces) & True Anonymous Public Access.**
