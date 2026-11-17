# Vertical Slice: OmniChannel WhatsApp Engine & Single Media Repository (`ADR-0009` / `ADR-0010`)

SoftForge's **WhatsApp API Hub** (`/crm/wpp/whatsapp` under **Canais** in the `Conversa` App, transparently redirecting `/canais/*` and `/crm/canais/*`) pairs a static **Go** engine ([whatsmeow](https://github.com/tulir/whatsmeow)) backed by **PostgreSQL** (`whatsmeow` schema) with **3 combinable objectives per instance**, an asynchronous **Multi-Webhook Fan-Out** dispatcher (`Arq`), and **`Arquivos` (`ARQ-XXXX`) as the Single Media Repository on the API** (`SHA-256` zero-copy deduplication, `HTTP Range 206`, `ETag 304`, `?thumb=1` WebP, HMAC signed URLs, `> 15 MB` worker rescue, and Protected Vault Lock).

---

## 1. Architectural Overview

```mermaid
flowchart LR
    subgraph Consumers["Connected Systems"]
        UI["/crm/wpp Dashboard"]
        ExtA["Conversa / OmniChannel Modules"]
        ExtB["RDO / Derived Apps / Bots"]
    end

    subgraph Backend["apps/api (FastAPI)"]
        Router["router.py + hub_api.py (/api/wa)"]
        Fanout["webhook_fanout.py (Arq Retry)"]
        Bridge["media_storage_bridge.py (ARQ-XXXX)"]
        DB[(PostgreSQL public)]
    end

    subgraph Sidecar["services/whatsapp-gateway (Go 1.26)"]
        Gateway["main.go + protocol_actions.go"]
        WMStore[(PostgreSQL schema whatsmeow)]
    end

    subgraph Meta["WhatsApp Network"]
        Network["WhatsApp Servers"]
    end

    UI --> Router
    ExtA <-->|apikey wpp_live_...| Router
    ExtB <-->|apikey / Bearer sf_live_...| Router
    Router --> Bridge
    Router --> DB
    Router <-->|REST HTTP| Gateway
    Gateway -->|HMAC Webhook| Router
    Router --> Fanout
    Fanout -->|POST Multi-Webhook| ExtA
    Fanout -->|POST Multi-Webhook| ExtB
    Gateway --> WMStore
    Gateway <-->|Noise / Signal E2E| Network
```

---

## 2. Core Components

### 2.1 Go Gateway Engine (`services/whatsapp-gateway/`)
* **Runtime:** Go 1.26 (`CGO_ENABLED=0` static binary) + `go.mau.fi/whatsmeow`.
* **PostgreSQL Session Store (`store_helpers.go`):** Stores Signal E2E keys in an isolated `whatsmeow` PostgreSQL schema (`search_path=whatsmeow,public`) with automatic one-shot migration from legacy `sessions.db`.
* **Full Protocol Parity (`protocol_actions.go`):** Quoted replies (`ContextInfo`), group mentions (`mentioned_jids` & `mention_all`), stickers, reactions (`BuildReaction`), message editing (`BuildEdit`), message revoke (`BuildRevoke`), chat presence (`SendChatPresence`), read receipts (`MarkRead` + `*events.Receipt`), on-demand `BuildHistorySyncRequest`, and raw E2E `DownloadMediaWithPath`.

### 2.2 FastAPI Vertical Slice (`apps/api/src/slices/whatsapp/`)
* **`models.py`:**
  * `WhatsAppInstance`: Multi-tenant instance with dedicated `apikey` (`wpp_live_...`, SHA-256 hash + authenticated encryption for rotation and outbound webhook headers).
  * `WhatsAppInstanceWebhook` & `WhatsAppWebhookDelivery`: Multi-Webhook subscriptions (`UniqueConstraint("instance_id", "url")`) and auditable HTTP delivery logs with exponential `Arq` retries.
* **`hub_api.py` (`ADR-0009` — Dual `/api/wa/*` Surface):**
  * **Layer A (Instance Operations, Messaging & Protocol `/api/wa/*`):** `GET /instance/status`, `POST /instance/connect` (non-destructive upsert by `(instance_id, url)`), `POST /instance/reconnect`, `GET /instance/qr`, `POST|DELETE /instance/logout`, `POST /send/text`, `POST /send/media` (URL, base64, or `ARQ-XXXX`), `POST /send/reaction`, `POST /message/edit`, `POST /message/revoke`, `POST /chat/presence`, `POST /chat/mark-read`, `GET /group/list`, `POST /user/avatar`, `POST /chat/history-sync`, and `POST /message/downloadmedia`.
  * **Layer B (Rich Data & Media REST `/api/wa/data/*`):** `GET /data/instances`, `GET /data/chats`, `GET /data/groups`, `GET /data/contacts`, `GET /data/messages`, and `GET /data/media/{ARQ-XXXX}` (authenticated binary streaming blocking `scope="personal"`).
* **`media_storage_bridge.py` (`ADR-0008` — Unified Media Hub):**
  * Automatically archives inbound, outbound, and decrypted WhatsApp media into `stored_files` (`ARQ-XXXX`) with `checksum_sha256` deduplication (`storage_file_module_links`).

---

## 3. External Hub Endpoints (`/api/wa/*` & `/api/v1/wa/*`)

| Method | Path | Layer | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/wa/instance/status` | Drop-in | Connection state (`Connected`, `LoggedIn`, `JID`, `Name`) |
| `POST` | `/api/wa/instance/connect` | Drop-in | Upserts subscriber webhook without overwriting peers & starts session |
| `POST` | `/api/wa/instance/reconnect` | Drop-in | Reconnects WhatsApp socket without logging out |
| `GET` | `/api/wa/instance/qr` | Drop-in | Retrieves pairing QR Code |
| `POST` | `/api/wa/send/text` | Drop-in | Sends text with `quoted`, `mentionedJid`, and `mentionAll` |
| `POST` | `/api/wa/send/media` | Drop-in | Sends media via URL, base64, or `ARQ-XXXX` code |
| `POST` | `/api/wa/send/reaction` | Drop-in | Sends or clears emoji reaction |
| `POST` | `/api/wa/message/edit` | Drop-in | Edits previously sent message |
| `POST` | `/api/wa/message/revoke` | Drop-in | Revokes message for everyone |
| `GET` | `/api/wa/group/list` | Drop-in | Lists active `@g.us` groups |
| `POST` | `/api/wa/message/downloadmedia` | Drop-in | Decrypts E2E media to base64 and archives as `ARQ-XXXX` |
| `GET` | `/api/wa/data/chats` | Data REST | Paginated 1:1 & group conversations |
| `GET` | `/api/wa/data/messages` | Data REST | Paginated messages enriched with `stored_file_code` (`ARQ-XXXX`) |
| `GET` | `/api/wa/data/media` | Media Vault | Paginated catalog of the Single Media Repository |
| `GET` | `/api/wa/data/media/by-sha256/{sha256}` | Media Vault | `O(1)` pre-flight deduplication lookup |
| `POST` | `/api/wa/data/media` | Media Vault | Deduplicated multipart/JSON upload returning `ARQ-XXXX` |
| `GET` | `/api/wa/data/media/{code_or_id}` | Media Vault | High-performance streaming (`HTTP Range 206`, `ETag 304`, `?thumb=1` WebP) |
| `POST` | `/api/wa/data/media/{code_or_id}/sign` | Media Vault | Generates short-lived `HMAC-SHA256` signed media URLs |
| `GET` | `/api/wa/media/s/{signed_token}` | Media Vault | Public temporary streaming verified by HMAC signature |
| `POST` | `/api/wa/data/media/{code_or_id}/links` | Media Vault | Zero-copy OmniChannel link to Deals, Tickets, Bookings, or external records |
