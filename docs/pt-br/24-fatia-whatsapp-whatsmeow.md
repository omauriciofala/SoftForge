# Fatia Vertical: Integração WhatsApp (whatsmeow Gateway)

A integração com o WhatsApp no SoftForge foi projetada combinando a robustez do microserviço sidecar em **Go** ([whatsmeow](https://github.com/tulir/whatsmeow)) com a arquitetura de fatias verticais e isolamento multi-tenant do **FastAPI**.

---

## 1. Visão Geral Arquitetural

```mermaid
flowchart LR
    subgraph Frontend["apps/web"]
        UI["Tela de Gestão WhatsApp"]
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

    subgraph Meta["Rede WhatsApp"]
        Network["Servidores WhatsApp"]
    end

    UI --> Router
    Router --> Service
    Service --> DB
    Service <-->|REST HTTP| Gateway
    Gateway <-->|Webhooks| Router
    Gateway <-->|Noise / Signal E2E| Network
```

---

## 2. Componentes

### 2.1 Microserviço Sidecar em Go (`services/whatsapp-gateway/`)
* **Linguagem:** Go 1.23
* **Biblioteca:** `go.mau.fi/whatsmeow`
* **Consumo de Memória:** ~20MB a 50MB por sessão ativa
* **Persistência de Sessão:** SQLite ou PostgreSQL
* **Webhooks:** Notificações de eventos em tempo real com assinatura HMAC-SHA256 (`X-Webhook-Signature`).

### 2.2 Fatia Vertical FastAPI (`apps/api/src/slices/whatsapp/`)
* **`models.py`:**
  * `WhatsAppInstance`: Entidade multi-tenant protegida por `workspace_id`.
  * `WhatsAppConversation`: Conversa permanente identificada por código exclusivo `#xxxx` (ex: `#A8F2`), isolando o histórico e anexos por contato.
  * `WhatsAppMessage`: Histórico auditável de mensagens de texto e anexos de mídia (`media_type`, `media_url`, `caption`, `media_filename`).
* **`service.py`:**
  * Comunicação assíncrona HTTP via `httpx.AsyncClient`.
  * Geração e resolução de conversas com códigos `#xxxx`.
  * Envio e recebimento de mídias (fotos, vídeos, áudios PTT nativos e documentos).
  * Fallbacks resilientes e compatibilidade com mock para testes.
  * Processador de eventos de webhook para atualização automática de status e mensagens recebidas.
* **`media_storage_bridge.py` (`ADR-0008` — Unificação de Mídias em `Arquivos`):**
  * Toda mídia recebida ou enviada no WhatsApp/Conversa (`image`, `document`, `video`, `audio`/PTT `.ogg` e `sticker` `.webp`) é ingerida diretamente em `stored_files` (`/var/repo/<dominio>/uploads/ws/<slug>/crm/...`) com código curto `ARQ-XXXX`, hash `checksum_sha256` (deduplicando encaminhamentos idênticos no workspace via `storage_file_module_links`), miniatura WebP, vínculo automático com `Pessoas` (`/pes`) e remoção imediata do arquivo temporário do sidecar Go.
  * Suporta envio de arquivos já catalogados em `Arquivos` via `stored_file_id` (`StorageFilePickerModal`), compatibilidade retroativa na rota `/api/v1/whatsapp/media/{instance_id}/{filename}`, sinalização discreta `media_deleted` quando um arquivo é excluído permanentemente em `Arquivos` e migração histórica idempotente via `python tools/scripts/backfill_whatsapp_media_to_storage.py --cleanup-gateway-files`.
* **`router.py`:**
  * Endpoints RESTful protegidos por RBAC (`require_workspace_role`).

---

## 3. Endpoints da API

| Método | Rota | Papel Mínimo | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `MEMBER` | Cria nova instância |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `VIEWER` | Lista instâncias do workspace |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `VIEWER` | Detalhes da instância |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `MEMBER` | Atualiza parâmetros |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}` | `ADMIN` | Exclui instância |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/start` | `MEMBER` | Inicia pareamento e retorna QR Code |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/qr` | `VIEWER` | Consulta QR Code atual |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/status` | `VIEWER` | Consulta status de conexão |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/disconnect` | `MEMBER` | Desconecta sessão |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages` | `MEMBER` | Envia mensagem de texto |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages/media` | `MEMBER` | Envia mídia (foto, vídeo, áudio PTT ou documento) |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/conversations` | `VIEWER` | Lista conversas identificadas por `#xxxx` |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/conversations/{conv_id}/media` | `VIEWER` | Lista anexos de mídia da conversa `#xxxx` |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/messages` | `VIEWER` | Histórico de mensagens |
| `POST` | `/api/v1/whatsapp/webhook` | Público (Validado) | Webhook receiver do gateway |

