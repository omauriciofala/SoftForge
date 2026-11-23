# AI Architecture: Provider Catalog, Agêntico Centralization, Transcription & SSE Chat

> **Extensible AI provider catalog with at-rest `encv1:` encryption, capability routing with automatic fallback, Assistants & Prompts in Agêntico (`/ia/*`), on-demand Conversa audio transcription, and real-time SSE AI Chat.**

---

## 1. Architecture Overview

SoftForge centralizes AI credential governance, assistant personas, prompt templates, knowledge retrieval (RAG), and MCP tooling under the **`Agêntico`** app (`/ia/*`), while downstream surfaces (`Home`, `Conversa`) consume those capabilities through a decoupled gateway (`apps/api/src/slices/ai_providers/gateway.py`).

- **Extensible Providers (`ai_providers`):** First-class `openrouter` (discovering chat, `audio_transcription`, and `embeddings` models via `GET /models?output_modalities=all` using `architecture.output_modalities` and executing native `POST /audio/transcriptions` with base64 JSON `input_audio` + automatic `multipart/form-data` fallback on HTTP `400`/`415`/`422` for `openai/whisper-large-v3-turbo`) and `groq` drivers, generic `openai_compatible` driver, plus backwards-compatible `openai`, `gemini`, and `anthropic` drivers.
- **At-Rest Security (`encv1:`):** API keys are encrypted at rest via `SHA256-CTR + HMAC-SHA256` derived from `SECRET_KEY` and masked in all API responses.
- **Capability Routing & Telemetry:** Independent primary and fallback routes per capability (`chat`, `audio_transcription`, `fast_task`, `embeddings`) with structured logging into `ai_usage_logs`.
- **Agêntico Centralization (`/ia/*`):** Keeps `/ia` opening at `/ia/tarefas` (*Orquestração*) while grouping `Provedores` (`/ia/provedores`), `Assistentes` (`/ia/assistentes`), `Prompts` (`/ia/prompts`), `Skills` (`/ia/skills`), `Conhecimento / RAG` (`/ia/rag`), and `Servidor MCP` (`/ia/mcp`) without interfering with public Skills Hub routes.
- **Conversa On-Demand Transcription:** Adds explicit **Transcrever** / **Re-transcrever** controls in `<ChatAudioPlayer />` across Inbox and Groups, backed by `stored_file_id` deduplication, persistent DB columns, and `?q=` search matching `transcription_text`.
- **AI Assistant (`/home/chat`):** Integrates Assistants, Catalog model overrides, Prompt templates (`{{var}}`), Knowledge RAG toggle, and real-time `text/event-stream` SSE streaming (`POST .../messages/stream`) with **AbortController** stop control and no duplicate API Key modal.
