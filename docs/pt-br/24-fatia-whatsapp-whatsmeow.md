# Fatia Vertical: WhatsApp API Hub Nativo (`whatsmeow` Gateway — `ADR-0009`)

O **WhatsApp API Hub** do SoftForge combina um motor nativo em **Go** ([whatsmeow](https://github.com/tulir/whatsmeow)) com persistência criptográfica em **PostgreSQL** (`schema whatsmeow`), Fan-Out **Multi-Webhook** assíncrono (`Arq`) e exposição HTTP Dual (`/api/wa/*` e `/api/v1/wa/*`), permitindo que múltiplos sistemas externos (`conversa.redepronta.com`, `rdo.redepronta.com`, projetos derivados e automações) conectem-se a uma única API central no servidor sem duplicar engines de WhatsApp.

---

## 1. Visão Geral Arquitetural

```mermaid
flowchart LR
    subgraph Consumers["Sistemas Consumidores"]
        UI["Painel /crm/wpp"]
        ExtA["Conversa / Drop-in"]
        ExtB["RDO / Forks / Bots"]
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

    subgraph Meta["Rede WhatsApp"]
        Network["Servidores WhatsApp"]
    end

    UI --> Router
    ExtA <-->|apikey wpp_live_...| Router
    ExtB <-->|apikey / Bearer sf_live_...| Router
    Router --> Bridge
    Router --> DB
    Router <-->|REST HTTP| Gateway
    Gateway -->|Webhook HMAC| Router
    Router --> Fanout
    Fanout -->|POST Multi-Webhook| ExtA
    Fanout -->|POST Multi-Webhook| ExtB
    Gateway --> WMStore
    Gateway <-->|Noise / Signal E2E| Network
```

---

## 2. Componentes Principais

### 2.1 Engine Go (`services/whatsapp-gateway/`)
* **Linguagem & Runtime:** Go 1.26 (`CGO_ENABLED=0`, binário estático leve) + `go.mau.fi/whatsmeow`.
* **Persistência Signal E2E (`store_helpers.go`):** Armazena chaves criptográficas no PostgreSQL em schema isolado `whatsmeow` (`search_path=whatsmeow,public`), com `DeviceProps.RequireFullSync = true` (`PlatformType = DESKTOP`, `FullSyncDaysLimit = 3650`, `SupportGroupHistory = true`, `OnDemandReady = true`) para receber histórico integral (`INITIAL_BOOTSTRAP`, `RECENT` e `FULL`) ao escanear o QR Code.
* **HistorySync Assíncrono & Reconciliação Real (`main.go`):** Processa `HistorySync` sem truncamento em goroutine dedicada com download concorrente controlado (fotos, áudios, documentos, figurinhas e vídeos `<= 15 MB`, retendo metadados E2E `raw_media_info` para vídeos `> 15 MB`) e expõe `GET /api/sessions` para reconciliação instantânea de status real em `list_instances`.
* **Paridade Completa de Protocolo (`protocol_actions.go`):** Respostas citadas (`ContextInfo`), menções em grupos (`mentioned_jids` e `mention_all` / `@todos`), figurinhas (`sticker`), reações (`BuildReaction`), edição de mensagens (`BuildEdit`), exclusão para todos (`BuildRevoke`), presença (`SendChatPresence`), recibos de leitura (`MarkRead` + `*events.Receipt`), `HistorySync` sob demanda (`BuildHistorySyncRequest`) e descriptografia E2E sob demanda (`DownloadMediaWithPath`).

### 2.2 Fatia Vertical FastAPI (`apps/api/src/slices/whatsapp/`)
* **`models.py`:**
  * `WhatsAppInstance`: Instância multi-tenant com `apikey` dedicada (`wpp_live_...`, lookup SHA-256 + cifra autenticada reversível para exibição/rotação no painel e cabeçalho `apikey` nos webhooks).
  * `WhatsAppInstanceWebhook` & `WhatsAppWebhookDelivery`: Assinaturas Multi-Webhook (`UniqueConstraint("instance_id", "url")`) e histórico auditável de entregas HTTP com retentativas exponenciais no `Arq`.
  * `WhatsAppConversation` & `WhatsAppMessage`: Conversas (`#xxxx`, 1:1 e grupos `@g.us`) e mensagens com `external_id`, citações, menções, reações JSON e flags `is_edited` / `is_revoked`.
* **`hub_api.py` (`ADR-0009` — Contrato HTTP Dual `/api/wa/*`):**
  * **Camada A (Operações de Instância, Mensageria e Protocolo `/api/wa/*`):** `GET /instance/status`, `POST /instance/connect` (upsert seguro por URL sem sobrescrever outros sistemas conectados), `POST /instance/reconnect`, `GET /instance/qr`, `POST|DELETE /instance/logout`, `POST /send/text`, `POST /send/media` (aceita URL, base64 ou código `ARQ-XXXX`), `POST /send/reaction`, `POST /message/edit`, `POST /message/revoke`, `POST /chat/presence`, `POST /chat/mark-read`, `GET /group/list`, `POST /user/avatar`, `POST /chat/history-sync` e `POST /message/downloadmedia`.
  * **Camada B (API REST Rica de Dados e Mídias `/api/wa/data/*`):** `GET /data/instances`, `GET /data/chats`, `GET /data/groups`, `GET /data/contacts`, `GET /data/messages` e `GET /data/media/{ARQ-XXXX}` (streaming binário autenticado via `apikey` com bloqueio estrito de arquivos `scope="personal"`).
* **`media_storage_bridge.py` (`ADR-0008` — Unificação de Mídias em `Arquivos`):**
  * Toda mídia recebida, enviada, sincronizada via `HistorySync` ou baixada via `/message/downloadmedia` é ingerida em `stored_files` (`ARQ-XXXX`) com deduplicação `checksum_sha256` (`storage_file_module_links`) e vínculo automático com `Pessoas` (`/pes`).
* **Ciclo de Vida de Sessões em `/crm/inbox` e Histórico em `/crm/contatos`:**
  * Cada atendimento 1:1 (`ConversaThread`) registra carimbo de **Início (`started_at`)** e **Fim (`closed_at`)**. O botão **Encerrar** em `/crm/inbox` encerra silenciosamente o atendimento e retira o contato da sub-sidebar ativa; novos contatos futuros abrem uma nova sessão independente, enquanto todas as sessões encerradas e em andamento são auditáveis via menu kebab **Histórico** (`/crm/contatos/<id>/historico`).

---

## 3. Endpoints Principais

### 3.1 Gestão Interna por Workspace (JWT / RBAC)

| Método | Rota | Papel Mínimo | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `MEMBER` | Cria instância com `apikey` dedicada |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances` | `VIEWER` | Lista instâncias do workspace |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/rotate-key` | `ADMIN` | Rotaciona a `apikey` da instância |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/webhooks` | `VIEWER` | Lista assinantes Multi-Webhook |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/webhooks` | `MEMBER` | Adiciona/atualiza assinante Multi-Webhook |
| `POST` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/webhooks/{wh_id}/test` | `MEMBER` | Dispara ping de teste assinado |
| `GET` | `/api/v1/workspaces/{workspace_id}/whatsapp/instances/{id}/webhooks/{wh_id}/deliveries` | `VIEWER` | Histórico de entregas HTTP |

### 3.2 WhatsApp API Hub Externo (`/api/wa/*` e `/api/v1/wa/*` — Header `apikey`)

| Método | Rota | Camada | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/wa/instance/status` | Drop-in | Status `Connected`, `LoggedIn`, `JID` e `Name` |
| `POST` | `/api/wa/instance/connect` | Drop-in | Registra webhook assinante (sem apagar outros) e conecta |
| `POST` | `/api/wa/instance/reconnect` | Drop-in | Reconecta WebSocket sem logout |
| `GET` | `/api/wa/instance/qr` | Drop-in | Retorna QR Code (`qrcode` / `base64`) |
| `POST` | `/api/wa/send/text` | Drop-in | Envia texto com citação (`quoted`) e menções (`mentionedJid` / `mentionAll`) |
| `POST` | `/api/wa/send/media` | Drop-in | Envia mídia via URL, base64 ou `ARQ-XXXX` |
| `POST` | `/api/wa/send/reaction` | Drop-in | Envia/remove reação emoji |
| `POST` | `/api/wa/message/edit` | Drop-in | Edita texto de mensagem enviada |
| `POST` | `/api/wa/message/revoke` | Drop-in | Apaga mensagem para todos |
| `GET` | `/api/wa/group/list` | Drop-in | Lista grupos `@g.us` e participantes |
| `POST` | `/api/wa/message/downloadmedia` | Drop-in | Baixa/descriptografa mídia em base64 e cataloga `ARQ-XXXX` |
| `GET` | `/api/wa/data/chats` | Data REST | Conversas paginadas (1:1 e grupos) |
| `GET` | `/api/wa/data/messages` | Data REST | Mensagens enriquecidas com `stored_file_code` (`ARQ-XXXX`) |
| `GET` | `/api/wa/data/media/{code_or_id}` | Data REST | Download binário autenticado de `ARQ-XXXX` |
