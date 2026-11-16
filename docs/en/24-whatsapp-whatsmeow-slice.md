# Vertical Slice: WhatsApp Integration (whatsmeow Gateway)

The WhatsApp integration in SoftForge is architected by combining a lightweight **Go** sidecar microservice ([whatsmeow](https://github.com/tulir/whatsmeow)) with the multi-tenant vertical slice architecture of **FastAPI**.

---

## 1. Architectural Overview

```mermaid
flowchart LR
    subgraph Frontend["apps/web"]
        UI["WhatsApp Management Dashboard"]
    end

    subgraph Backend["apps/api (FastAPI)"]
        Router["src/slices/whatsapp/router.py"]
        Service["src/slices/whatsapp/service.py"]
        DB[(PostgreSQL / SQLite)]
    end

    subgraph Sidecar["services/whatsapp-gateway (Go)"]
        Gateway["main.go (whatsmeow)"]
        Store[(Session DB)]
    end

    subgraph Meta["WhatsApp Network"]
        Network["WhatsApp Servers"]
    end

    UI --> Router
    Router --> Service
    Service --> DB
    Service <-->|REST HTTP| Gateway
    Gateway <-->|Webhooks| Router
    Gateway <-->|Noise / Signal E2E| Network
```

---

## 2. Core Components

### 2.1 Go Sidecar Microservice (`services/whatsapp-gateway/`)
* **Language:** Go 1.23
* **Library:** `go.mau.fi/whatsmeow`
* **RAM Footprint:** ~20MB to 50MB per active connection
* **Session Store:** SQLite or PostgreSQL
* **Webhooks:** Real-time event notifications signed with HMAC-SHA256 (`X-Webhook-Signature`).

### 2.2 FastAPI Vertical Slice (`apps/api/src/slices/whatsapp/`)
* **`models.py`:**
  * `WhatsAppInstance`: Multi-tenant entity scoped by `workspace_id`.
  * `WhatsAppConversation`: Continuous conversation identified by a unique `#xxxx` code (e.g., `#A8F2`), isolating chat history and media attachments per contact.
  * `WhatsAppMessage`: Inbound and outbound message and media attachment history (`media_type`, `media_url`, `caption`, `media_filename`).
* **`service.py`:**
  * Asynchronous HTTP communication via `httpx.AsyncClient`.
  * Generation and lookup of conversations with `#xxxx` codes.
  * Sending and receiving media (photos, videos, native PTT voice notes, and documents).
  * Mock-resilient fallbacks for CI and test environments.
  * Inbound webhook parser updating instance status and recording incoming chat messages.
* **`media_storage_bridge.py` (`ADR-0008` — Unified Media Storage in `Arquivos`):**
  * All inbound and outbound WhatsApp/Conversa media (`image`, `document`, `video`, `audio`/PTT `.ogg`, and `sticker` `.webp`) is ingested directly into `stored_files` (`/var/repo/<domain>/uploads/ws/<slug>/crm/...`) with an `ARQ-XXXX` short code, `checksum_sha256` multi-origin deduplication (`storage_file_module_links`), WebP thumbnail generation, automatic `Pessoas` (`/pes`) linking, and temporary gateway file cleanup.
  * Supports sending existing `Arquivos` items via `stored_file_id` (`StorageFilePickerModal`), backward-compatible resolution on `/api/v1/whatsapp/media/{instance_id}/{filename}`, discrete `media_deleted` state when permanently deleted in `Arquivos`, and idempotent historical backfill via `python tools/scripts/backfill_whatsapp_media_to_storage.py --cleanup-gateway-files`.
* **`router.py`:**
  * Strict RBAC-protected REST endpoints (`require_workspace_role`).

---

## 3. API Endpoints

| Method | Path | Min Role | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `MEMBER` | Create a new WhatsApp instance |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `VIEWER` | List workspace instances |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `VIEWER` | Retrieve instance details |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `MEMBER` | Update instance parameters |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `ADMIN` | Delete instance |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/start` | `MEMBER` | Initialize pairing & obtain QR Code |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/qr` | `VIEWER` | Retrieve current QR Code |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/status` | `VIEWER` | Check connection status |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/disconnect` | `MEMBER` | Disconnect session |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages` | `MEMBER` | Send outbound text message |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages/media` | `MEMBER` | Send media attachment (photo, video, audio PTT or doc) |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/conversations` | `VIEWER` | List conversations identified by `#xxxx` |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/conversations/{conv_id}/media` | `VIEWER` | List isolated media attachments for conversation `#xxxx` |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages` | `VIEWER` | Retrieve message history |
| `POST` | `/api/v1/whatsapp/webhook` | Public (Signed) | Gateway webhook event receiver |

