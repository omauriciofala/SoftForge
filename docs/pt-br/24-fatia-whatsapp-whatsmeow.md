# Fatia Vertical: Motor OmniChannel WhatsApp & Repositório Único de Mídias (`ADR-0009` / `ADR-0010`)

O **SoftForge WhatsApp API Hub** (`/crm/wpp/whatsapp` no menu **Canais** do App `Conversa`, com redirecionamento transparente a partir de `/canais/*` e `/crm/canais/*`) combina um motor nativo em **Go** ([whatsmeow](https://github.com/tulir/whatsmeow)) com persistência criptográfica em **PostgreSQL** (`schema whatsmeow`), Fan-Out **Multi-Webhook** assíncrono (`Arq`), **3 Objetivos combináveis por conexão** e o **Repositório Único de Mídias na API (`Arquivos` · `ARQ-XXXX`)** — garantindo economia de espaço em disco (deduplicação `SHA-256` zero-cópia), alta performance (`HTTP Range 206` + `ETag 304` + `?thumb=1` WebP + URL assinada HMAC) e preservação perpétua do acervo gerado pelo WhatsApp.

---

## 1. Visão Geral Arquitetural

```mermaid
flowchart LR
    subgraph Consumers["Sistemas Consumidores & Módulos"]
        UI["Painel /crm/wpp"]
        Omni["Conversa / Negócios / Tickets / Agenda"]
        ExtB["RDO / Forks / Sistemas Externos"]
    end

    subgraph Backend["apps/api (FastAPI + Worker Arq)"]
        Router["router.py + hub_api.py (/api/wa)"]
        Fanout["webhook_fanout.py (Arq Retry)"]
        Repo["media_repository.py + Arquivos (ARQ-XXXX)"]
        Rescue["rescue_whatsapp_pending_media_task (>15MB)"]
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
    Omni <--> Router
    ExtB <-->|apikey wpp_live_... / sf_live_...| Router
    Router --> Repo
    Rescue --> Repo
    Router --> DB
    Router <-->|REST HTTP| Gateway
    Gateway -->|Webhook HMAC| Router
    Router --> Fanout
    Fanout -->|POST Multi-Webhook + signed_url| ExtB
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
* **`media_storage_bridge.py` & `media_repository.py` (`ADR-0008` + `ADR-0010` — 3 Objetivos & Repositório Único de Mídias na API):**
  * **3 Objetivos por Instância (`WhatsAppInstance`):**
    1. **Conversação & OmniChannel (`enable_conversa`):** Alimenta `Conversa`, Grupos, Negócios, Tickets e Agendamentos.
    2. **Repositório Único em `Arquivos` (`enable_storage_vault = True` — Sempre Ativo):** 100% das conexões persistem mensagens no Motor e deduplicam mídias (`SHA-256`) como `ARQ-XXXX`, inclusive com resgate assíncrono no `Arq` (`rescue_whatsapp_pending_media_task`) para vídeos `> 15 MB` antes que os links E2E da Meta expirem, e **Trava de Acervo Protegido (`is_protected_vault`)** que impede exclusão física por operadores comuns.
    3. **Agêntico pelo WhatsApp (`enable_agentic`):** Slot estruturado reservado para operação autônoma futura de agentes IA.
  * **Consumo Externo Controlado (`enable_external_api`):** Permite ativar/suspender o consumo M2M via `apikey` e o disparo de Multi-Webhooks por instância.
* **Ciclo de Vida de Sessões em `/crm/inbox`, Auto-Resolução > 72h, Formatação Híbrida e Carimbo de Contato (`/crm/inbox` & `/crm/grupos`):**
  * Cada atendimento 1:1 (`ConversaThread`) registra carimbo de **Início (`started_at`)** e **Fim (`closed_at`)**. O botão **Encerrar** em `/crm/inbox` encerra silenciosamente o atendimento e retira o contato da sub-sidebar ativa; novos contatos futuros abrem uma nova sessão independente, enquanto todas as sessões encerradas e em andamento são auditáveis via menu kebab **Histórico** (`/crm/contatos/<id>/historico`).
  * **Auto-Resolução por Inatividade (> 72h):** Tanto sessões 1:1 abertas quanto grupos monitorados sem interações há mais de **72 horas** são resolvidos/arquivados automaticamente pelo job periódico `Arq` (`sweep_inactive_conversa_sessions`), na listagem sob demanda (`GET /conversa/threads?status=open` / `GET /conversa/groups`), na importação de `HistorySync` e via endpoint `POST /conversa/maintenance/auto-resolve-inactive`.
  * **Carimbo de Contato & Formatação WhatsApp + Markdown:** O compositor único (`<ChatConversationComposer />`) em `/crm/inbox` e `/crm/grupos` oferece o seletor **Compartilhar Contato (Carimbo)** (unificando `Contatos`, `Pessoas`, participantes do grupo e contato avulso no formato `*Nome:* ...\n*Tel.:* XX X XXXX-XXXX`), além de o gateway Go converter cartões `vCard` recebidos (`ContactMessage` / `ContactsArrayMessage`) para o mesmo padrão e `<ChatFormattedBody />` renderizar simultaneamente sintaxe WhatsApp e Markdown.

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
| `GET` | `/api/wa/data/media` | Media Vault | Catálogo paginado do Repositório Único (filtros por tipo, SHA-256, módulo, pessoa, telefone) |
| `GET` | `/api/wa/data/media/by-sha256/{sha256}` | Media Vault | Pre-flight `O(1)` de deduplicação antes do upload |
| `POST` | `/api/wa/data/media` | Media Vault | Upload deduplicado (`multipart` ou `base64`/URL) retornando `ARQ-XXXX` |
| `GET` | `/api/wa/data/media/{code_or_id}` | Media Vault | Streaming de alta performance (`HTTP Range 206`, `ETag 304` e `?thumb=1` WebP) |
| `POST` | `/api/wa/data/media/{code_or_id}/sign` | Media Vault | Emite URL temporária assinada (`HMAC-SHA256`) sem expor `apikey` |
| `GET` | `/api/wa/media/s/{signed_token}` | Media Vault | Streaming público temporário validado por assinatura HMAC |
| `POST` | `/api/wa/data/media/{code_or_id}/links` | Media Vault | Vínculo OmniChannel Zero-Cópia a Negócios, Tickets, Agendamentos ou entidades externas |
