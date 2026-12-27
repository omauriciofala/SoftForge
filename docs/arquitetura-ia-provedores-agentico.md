# Arquitetura de IA: Catálogo de Provedores, Centralização no Agêntico, Transcrição e Chat SSE

> **Catálogo extensível de provedores com chaves cifradas em repouso (`encv1:`), roteamento por capacidade com fallback automático, Assistentes & Prompts no Agêntico (`/ia/*`), transcrição sob demanda no Conversa e Chat IA com Streaming SSE.**

---

## 1. Visão Geral da Arquitetura de IA

A plataforma SoftForge unifica a governança de Inteligência Artificial no App **`Agêntico`** (`/ia/*`) enquanto expõe capacidades de consumo direto nos demais Apps (`Home`, `Conversa`):

```mermaid
flowchart LR
    subgraph Admin["App Agêntico (/ia/*)"]
        P["Provedores (/ia/provedores)"]
        A["Assistentes (/ia/assistentes)"]
        T["Prompts (/ia/prompts)"]
        K["Conhecimento RAG (/ia/rag)"]
        M["Servidor MCP (/ia/mcp)"]
    end

    subgraph GW["Gateway Unificado (ai_providers/gateway.py)"]
        ENC["Cifragem encv1: (SHA256-CTR + HMAC-SHA256)"]
        RT["Roteamento por Capacidade (chat / audio_transcription / fast_task / embeddings)"]
        FB["Fallback Automático + Telemetria (ai_usage_logs)"]
    end

    subgraph Consumers["Consumidores"]
        CHAT["Assistente IA (/home/chat) · SSE Stream"]
        CONV["Conversa (/crm/inbox & /crm/grupos) · Transcrição"]
    end

    P --> GW
    A --> CHAT
    T --> CHAT
    K --> CHAT
    GW --> CHAT
    GW --> CONV
```

---

## 2. Catálogo Extensível de Provedores (`ai_providers`)

- **Drivers de 1ª classe e legado compatível:** `openrouter` (`openrouter.ai/api/v1`), `groq` (`api.groq.com/openai/v1`), `openai_compatible`, além de drivers retrocompatíveis `openai`, `gemini` e `anthropic`.
- **Segurança (`encv1:`):** Todas as chaves são cifradas em repouso em `ai_provider_connections.api_key_encrypted` com `SHA256-CTR + HMAC-SHA256` derivado de `SECRET_KEY`, nunca retornando em texto aberto nas APIs (`api_key_masked` + `api_key_last4`).
- **Descoberta de Modelos (`/sync-models`):** Sincroniza modelos remotos via `/models` (na **OpenRouter**, via `GET /models?output_modalities=all` para contemplar chat, transcrição e embeddings). A classificação inspeciona `architecture.output_modalities` (marcando `transcription` como `audio_transcription`, `embeddings` como `embeddings` e omitindo modalidades não textuais como `image`/`speech`/`video` do dropdown de chat), descobrindo automaticamente `openai/whisper-large-v3-turbo` tanto na OpenRouter quanto na Groq.
- **Transcrição Nativa Multiprovedor (`audio_transcription`):** `OpenRouterDriver`, `GroqDriver`, `OpenAiDriver` e `OpenAiCompatibleDriver` suportam transcrição de áudio. Na OpenRouter, `POST /audio/transcriptions` envia nativamente JSON `input_audio` em base64 (normalizando MIME do WhatsApp `audio/ogg; codecs=opus`/`.oga`/`.opus` para `ogg`) com fallback automático para `multipart/form-data` em respostas HTTP `400`/`415`/`422` e captura de `usage.seconds` e `usage.cost`.
- **Roteamento por Capacidade e Fallback (`ai_capability_routes`):** Permite definir conexão/modelo primário e fallback independente por capacidade (`chat`, `audio_transcription`, `fast_task`, `embeddings`).
- **Telemetria (`ai_usage_logs`):** Registra módulo de origem (`ai_chat`, `conversa_inbox`, `conversa_groups`), provedor, modelo, tokens, segundos de áudio, latência (`latency_ms`) e status/erro.

---

## 3. Centralização no App `Agêntico` (`/ia/*`)

- **Tela inicial preservada:** `/ia` continua abrindo em **Tarefas** (`/ia/tarefas`, seção *Orquestração*, `order: 5`).
- **Seção Plataforma IA:** Reúne em sequência:
  - **Provedores** (`/ia/provedores`)
  - **Assistentes** (`/ia/assistentes`)
  - **Prompts** (`/ia/prompts`, com detecção e preenchimento de variáveis `{{variavel}}`)
  - **Skills** (`/ia/skills`)
  - **Conhecimento / RAG** (`/ia/rag`, com aliases `/rag` e `/conhecimento`)
  - **Servidor MCP** (`/ia/mcp`, preservando rotas públicas desautenticadas do Skills Hub em `/mcp` e `/mcp/<slug>`)

---

## 4. Transcrição Sob Demanda no App `Conversa`

- Disponível nos áudios do **Inbox** (`/crm/inbox`) e dos **Grupos** (`/crm/grupos`) diretamente no componente `<ChatAudioPlayer />`.
- **Execution model:** 100% sob demanda (clique explícito em **Transcrever** ou **Re-transcrever** com `{ "force": true }`), sem disparo automático em fila.
- **Persistência & Dedup:** Resultado gravado nas colunas `transcription_*` de `conversa_thread_messages` e `conversa_whatsapp_group_messages`, reutilizando transcrição já concluída para o mesmo `stored_file_id` antes de chamar o Gateway.
- **Busca Unificada (`?q=`):** A barra de busca do Inbox e dos Grupos pesquisa também o texto transcrito (`transcription_text`).

---

## 5. Assistente IA (`/home/chat`) com Streaming SSE

- Consome Assistentes de `/ia/assistentes`, modelos habilitados do Catálogo (`/ia/provedores`) e templates com `{{variáveis}}` de `/ia/prompts`.
- **Streaming em tempo real (`POST .../messages/stream`):** Emite eventos SSE (`meta`, `delta`, `done`, `error`) com cabeçalhos anti-buffering (`Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`) e botão **Parar** (`AbortController`).
- Governança centralizada: sem modal duplicado de API Key ou override pessoal; caso o Workspace não possua provedor de chat configurado, direciona em 1 clique para `/ia/provedores`.
