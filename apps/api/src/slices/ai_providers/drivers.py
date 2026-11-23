"""Drivers extensíveis de Provedores de IA (`openrouter`, `groq`, `openai_compatible`, `openai`, `gemini`, `anthropic`)."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from src.config import settings
from src.core.errors import AppException
from src.slices.ai_providers.schemas import (
    AiCapabilityLiteral,
    AiDriverInfoResponse,
    ProviderSlugLiteral,
)


@dataclass(slots=True)
class DriverContext:
    api_key: str
    base_url: str | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class DiscoveredModel:
    model_id: str
    display_name: str
    capabilities: list[AiCapabilityLiteral]
    context_window: int | None = None
    pricing: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChatCompletionResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None


@dataclass(slots=True)
class ChatStreamChunk:
    delta: str
    is_final: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None


@dataclass(slots=True)
class TranscriptionResult:
    text: str
    audio_seconds: float | None = None
    language: str | None = None
    estimated_cost_usd: float | None = None


def is_demo_key(api_key: str) -> bool:
    clean = api_key.strip()
    return clean.startswith(("sk-demo", "test-")) and not clean.startswith("test-fail-")


def is_simulated_failure_key(api_key: str) -> bool:
    return api_key.strip().startswith("test-fail-")


def _estimate_tokens(text: str) -> int:
    clean = text.strip()
    if not clean:
        return 0
    return max(1, len(clean) // 4)


def _safe_float(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _safe_int(raw: Any) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _classify_model_capabilities(
    model_id: str,
    raw_item: dict[str, Any] | None = None,
) -> list[AiCapabilityLiteral]:
    lower = model_id.lower()
    if raw_item and isinstance(raw_item.get("architecture"), dict):
        arch = raw_item["architecture"]
        raw_out = arch.get("output_modalities")
        if isinstance(raw_out, list) and raw_out:
            out_mods = {str(mod).strip().lower() for mod in raw_out if mod is not None}
            if "transcription" in out_mods:
                return ["audio_transcription"]
            if "embeddings" in out_mods or "embedding" in out_mods:
                return ["embeddings"]
            if "text" not in out_mods:
                return []
        modality = str(arch.get("modality") or "").lower()
        if "transcription" in modality:
            return ["audio_transcription"]
        if "embedding" in modality:
            return ["embeddings"]

    if "whisper" in lower or "transcrib" in lower or "stt" in lower:
        return ["audio_transcription"]
    if "embed" in lower or "text-embedding" in lower or "bge-" in lower:
        return ["embeddings"]
    caps: list[AiCapabilityLiteral] = ["chat"]
    if any(tok in lower for tok in ("mini", "flash", "haiku", "instant", "8b", "nano", "gemma", "small")):
        caps.append("fast_task")
    return caps


def _resolve_audio_format_and_mime(filename: str, mime_type: str) -> tuple[str, str, str]:
    """Normaliza formato OpenRouter `input_audio`, MIME multipart limpo e nome de arquivo."""
    clean_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    path = Path(filename or "audio.ogg")
    ext = path.suffix.lower().lstrip(".")
    stem = path.stem or "audio"

    format_map = {
        "ogg": ("ogg", "audio/ogg", f"{stem}.ogg"),
        "oga": ("ogg", "audio/ogg", f"{stem}.ogg"),
        "opus": ("ogg", "audio/ogg", f"{stem}.ogg"),
        "mp3": ("mp3", "audio/mpeg", f"{stem}.mp3"),
        "mpeg": ("mp3", "audio/mpeg", f"{stem}.mp3"),
        "wav": ("wav", "audio/wav", f"{stem}.wav"),
        "wave": ("wav", "audio/wav", f"{stem}.wav"),
        "m4a": ("m4a", "audio/mp4", f"{stem}.m4a"),
        "mp4": ("m4a", "audio/mp4", f"{stem}.m4a"),
        "flac": ("flac", "audio/flac", f"{stem}.flac"),
        "webm": ("webm", "audio/webm", f"{stem}.webm"),
        "aac": ("aac", "audio/aac", f"{stem}.aac"),
    }
    if ext in format_map:
        return format_map[ext]

    mime_map = {
        "audio/ogg": format_map["ogg"],
        "audio/opus": format_map["ogg"],
        "application/ogg": format_map["ogg"],
        "audio/mpeg": format_map["mp3"],
        "audio/mp3": format_map["mp3"],
        "audio/wav": format_map["wav"],
        "audio/x-wav": format_map["wav"],
        "audio/wave": format_map["wav"],
        "audio/mp4": format_map["m4a"],
        "audio/x-m4a": format_map["m4a"],
        "audio/m4a": format_map["m4a"],
        "audio/flac": format_map["flac"],
        "audio/webm": format_map["webm"],
        "audio/aac": format_map["aac"],
    }
    if clean_mime in mime_map:
        return mime_map[clean_mime]

    if "ogg" in (mime_type or "").lower() or "opus" in (mime_type or "").lower():
        return format_map["ogg"]

    subtype = clean_mime.split("/", 1)[1].removeprefix("x-") if "/" in clean_mime else "ogg"
    resolved_ext = ext or subtype or "ogg"
    return resolved_ext, (clean_mime or f"audio/{resolved_ext}"), f"{stem}.{resolved_ext}"


class AiProviderDriver(Protocol):
    slug: ProviderSlugLiteral
    label: str
    description: str
    default_base_url: str | None
    requires_base_url: bool
    supports_model_discovery: bool
    supported_capabilities: tuple[AiCapabilityLiteral, ...]

    async def list_models(self, ctx: DriverContext) -> list[DiscoveredModel]: ...

    async def chat_complete(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ChatCompletionResult: ...

    def chat_stream(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatStreamChunk]: ...

    async def transcribe_audio(
        self,
        ctx: DriverContext,
        model: str,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult: ...


class OpenAiCompatibleDriver:
    slug: ProviderSlugLiteral = "openai_compatible"
    label: str = "Compatível OpenAI"
    description: str = "Qualquer API compatível com o padrão /v1/chat/completions e /v1/models (Ollama, vLLM, Together, etc.)."
    default_base_url: str | None = "https://api.openai.com/v1"
    requires_base_url: bool = True
    supports_model_discovery: bool = True
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = (
        "chat",
        "audio_transcription",
        "fast_task",
        "embeddings",
    )

    def _resolve_root(self, ctx: DriverContext) -> str:
        root = (ctx.base_url or self.default_base_url or "").strip().rstrip("/")
        if not root:
            raise AppException(
                message=f"Informe a URL Base para o provedor '{self.label}'.",
                status_code=400,
                code="AI_PROVIDER_BASE_URL_REQUIRED",
            )
        return root

    def _build_headers(self, ctx: DriverContext, *, json_content: bool = True) -> dict[str, str]:
        headers: dict[str, str] = {
            "Authorization": f"Bearer {ctx.api_key.strip()}",
        }
        if json_content:
            headers["Content-Type"] = "application/json"
        for k, v in (ctx.extra_headers or {}).items():
            if k and v:
                headers[str(k)] = str(v)
        return headers

    def _demo_models(self) -> list[DiscoveredModel]:
        return [
            DiscoveredModel(
                model_id="openai/gpt-4o-mini",
                display_name="GPT-4o Mini (Demo)",
                capabilities=["chat", "fast_task"],
                context_window=128000,
            ),
            DiscoveredModel(
                model_id="meta-llama/llama-3.3-70b-instruct",
                display_name="Llama 3.3 70B Instruct (Demo)",
                capabilities=["chat"],
                context_window=131072,
            ),
        ]

    def _list_models_params(self) -> dict[str, str] | None:
        return None

    async def list_models(self, ctx: DriverContext) -> list[DiscoveredModel]:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada ao consultar modelos em {self.label}.",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            return self._demo_models()

        root = self._resolve_root(ctx)
        endpoint = root if root.endswith("/models") else f"{root}/models"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                endpoint,
                headers=self._build_headers(ctx, json_content=False),
                params=self._list_models_params(),
            )
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro ao listar modelos em {self.label} ({resp.status_code}): {resp.text[:250]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        payload = resp.json()
        raw_items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list):
            return []
        discovered: list[DiscoveredModel] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            display_name = str(item.get("name") or model_id).strip()
            ctx_window = _safe_int(item.get("context_length") or item.get("context_window"))
            pricing_raw = item.get("pricing")
            pricing = dict(pricing_raw) if isinstance(pricing_raw, dict) else {}
            discovered.append(
                DiscoveredModel(
                    model_id=model_id,
                    display_name=display_name[:200],
                    capabilities=_classify_model_capabilities(model_id, item),
                    context_window=ctx_window,
                    pricing=pricing,
                )
            )
        return discovered

    async def chat_complete(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ChatCompletionResult:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada na chamada {self.slug} ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "Olá")
            reply = (
                f"**[Resposta Simulada — {self.slug.upper()} · `{model}`]**\n\n"
                f"Recebi sua mensagem: *\"{last_user[:240]}\"*.\n\n"
                "Conexão configurada no Catálogo de Provedores (`/ia/provedores`) operando em modo determinístico."
            )
            p_tok = _estimate_tokens((system_prompt or "") + " " + last_user)
            c_tok = _estimate_tokens(reply)
            return ChatCompletionResult(
                content=reply,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=p_tok + c_tok,
                estimated_cost_usd=0.0,
            )

        root = self._resolve_root(ctx)
        endpoint = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
        payload_messages: list[dict[str, str]] = []
        if system_prompt and system_prompt.strip():
            payload_messages.append({"role": "system", "content": system_prompt.strip()})
        payload_messages.extend(messages)

        body: dict[str, Any] = {
            "model": model,
            "messages": payload_messages,
            "temperature": temperature,
        }
        if max_tokens is not None and max_tokens > 0:
            body["max_tokens"] = max_tokens

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(endpoint, headers=self._build_headers(ctx), json=body)

        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro na API {self.label} ({resp.status_code}): {resp.text[:300]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise AppException(
                message=f"Resposta vazia retornada por {self.label}.",
                status_code=502,
                code="AI_PROVIDER_EMPTY_RESPONSE",
            )
        content = str(choices[0].get("message", {}).get("content", "")).strip()
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        p_tok = _safe_int(usage.get("prompt_tokens")) or 0
        c_tok = _safe_int(usage.get("completion_tokens")) or 0
        t_tok = _safe_int(usage.get("total_tokens")) or (p_tok + c_tok)
        cost = _safe_float(usage.get("cost") or data.get("cost"))
        return ChatCompletionResult(
            content=content,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=t_tok,
            estimated_cost_usd=cost,
        )

    async def chat_stream(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatStreamChunk]:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada no stream {self.slug} ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            res = await self.chat_complete(
                ctx,
                model,
                messages,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            words = res.content.split(" ")
            step = max(1, min(4, len(words) // 4 or 1))
            for idx in range(0, len(words), step):
                chunk_str = " ".join(words[idx : idx + step])
                if idx + step < len(words):
                    chunk_str += " "
                yield ChatStreamChunk(delta=chunk_str)
            yield ChatStreamChunk(
                delta="",
                is_final=True,
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
                total_tokens=res.total_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
            )
            return

        root = self._resolve_root(ctx)
        endpoint = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
        payload_messages: list[dict[str, str]] = []
        if system_prompt and system_prompt.strip():
            payload_messages.append({"role": "system", "content": system_prompt.strip()})
        payload_messages.extend(messages)

        body: dict[str, Any] = {
            "model": model,
            "messages": payload_messages,
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens is not None and max_tokens > 0:
            body["max_tokens"] = max_tokens

        p_tok = 0
        c_tok = 0
        t_tok = 0
        cost: float | None = None
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream("POST", endpoint, headers=self._build_headers(ctx), json=body) as resp:
                if resp.status_code >= 400:
                    err_bytes = await resp.aread()
                    err_txt = err_bytes.decode("utf-8", errors="replace")[:300]
                    raise AppException(
                        message=f"Erro no stream {self.label} ({resp.status_code}): {err_txt}",
                        status_code=502,
                        code="AI_PROVIDER_ERROR",
                    )
                async for raw_line in resp.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_part = line[5:].strip()
                    if data_part == "[DONE]":
                        break
                    try:
                        event = json.loads(data_part)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    usage = event.get("usage")
                    if isinstance(usage, dict):
                        p_tok = _safe_int(usage.get("prompt_tokens")) or p_tok
                        c_tok = _safe_int(usage.get("completion_tokens")) or c_tok
                        t_tok = _safe_int(usage.get("total_tokens")) or t_tok
                        cost = _safe_float(usage.get("cost")) or cost
                    choices = event.get("choices") or []
                    if choices and isinstance(choices[0], dict):
                        delta_obj = choices[0].get("delta") or {}
                        delta_txt = delta_obj.get("content")
                        if isinstance(delta_txt, str) and delta_txt:
                            yield ChatStreamChunk(delta=delta_txt)

        yield ChatStreamChunk(
            delta="",
            is_final=True,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=t_tok or (p_tok + c_tok),
            estimated_cost_usd=cost,
        )

    async def transcribe_audio(
        self,
        ctx: DriverContext,
        model: str,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada na transcrição em {self.slug} ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if not audio_bytes:
            raise AppException(message="Arquivo de áudio vazio para transcrição.", status_code=400)
        if is_demo_key(ctx.api_key):
            dur = max(1.0, round(len(audio_bytes) / 1600.0, 2))
            lang = (language or "pt").strip()
            return TranscriptionResult(
                text=f"[Transcrição Demo · {self.slug}/{model}] Conteúdo de áudio ({len(audio_bytes)} bytes, idioma {lang}).",
                audio_seconds=dur,
                language=lang,
                estimated_cost_usd=0.0,
            )

        root = self._resolve_root(ctx)
        endpoint = root if root.endswith("/audio/transcriptions") else f"{root}/audio/transcriptions"
        form_data: dict[str, str] = {
            "model": model,
            "response_format": "verbose_json",
        }
        if language and language.strip():
            form_data["language"] = language.strip()
        if prompt and prompt.strip():
            form_data["prompt"] = prompt.strip()

        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                endpoint,
                headers=self._build_headers(ctx, json_content=False),
                data=form_data,
                files={"file": (filename or "audio.ogg", audio_bytes, mime_type or "audio/ogg")},
            )
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro ao transcrever áudio em {self.label} ({resp.status_code}): {resp.text[:300]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        data = resp.json()
        text_out = str(data.get("text") or "").strip()
        if not text_out:
            raise AppException(
                message=f"Transcrição vazia retornada por {self.label}.",
                status_code=502,
                code="AI_PROVIDER_EMPTY_RESPONSE",
            )
        return TranscriptionResult(
            text=text_out,
            audio_seconds=_safe_float(data.get("duration")),
            language=str(data.get("language") or language or "") or None,
            estimated_cost_usd=None,
        )


class OpenRouterDriver(OpenAiCompatibleDriver):
    slug: ProviderSlugLiteral = "openrouter"
    label: str = "OpenRouter"
    description: str = "Gateway multi-modelos unificado (OpenAI, Claude, Gemini, Llama, DeepSeek, Whisper) com catálogo dinâmico."
    default_base_url: str | None = "https://openrouter.ai/api/v1"
    requires_base_url: bool = False
    supports_model_discovery: bool = True
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = (
        "chat",
        "audio_transcription",
        "fast_task",
        "embeddings",
    )

    def _build_headers(self, ctx: DriverContext, *, json_content: bool = True) -> dict[str, str]:
        headers = super()._build_headers(ctx, json_content=json_content)
        headers.setdefault("HTTP-Referer", settings.FRONTEND_URL or "https://softforge.redepronta.com")
        headers.setdefault("X-Title", "SoftForge")
        return headers

    def _list_models_params(self) -> dict[str, str] | None:
        return {"output_modalities": "all"}

    def _demo_models(self) -> list[DiscoveredModel]:
        return [
            DiscoveredModel(
                model_id="openai/gpt-4o-mini",
                display_name="OpenAI: GPT-4o Mini",
                capabilities=["chat", "fast_task"],
                context_window=128000,
                pricing={"prompt": "0.00000015", "completion": "0.0000006"},
            ),
            DiscoveredModel(
                model_id="anthropic/claude-3.5-sonnet",
                display_name="Anthropic: Claude 3.5 Sonnet",
                capabilities=["chat"],
                context_window=200000,
                pricing={"prompt": "0.000003", "completion": "0.000015"},
            ),
            DiscoveredModel(
                model_id="google/gemini-2.5-flash",
                display_name="Google: Gemini 2.5 Flash",
                capabilities=["chat", "fast_task"],
                context_window=1048576,
                pricing={"prompt": "0.00000015", "completion": "0.0000006"},
            ),
            DiscoveredModel(
                model_id="openai/whisper-large-v3-turbo",
                display_name="OpenAI: Whisper Large v3 Turbo",
                capabilities=["audio_transcription"],
                context_window=None,
                pricing={"prompt": "0.000001"},
            ),
        ]

    async def transcribe_audio(
        self,
        ctx: DriverContext,
        model: str,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada na transcrição em {self.slug} ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if not audio_bytes:
            raise AppException(message="Arquivo de áudio vazio para transcrição.", status_code=400)
        if is_demo_key(ctx.api_key):
            dur = max(1.0, round(len(audio_bytes) / 1600.0, 2))
            lang = (language or "pt").strip()
            return TranscriptionResult(
                text=f"[Transcrição Demo · {self.slug}/{model}] Conteúdo de áudio ({len(audio_bytes)} bytes, idioma {lang}).",
                audio_seconds=dur,
                language=lang,
                estimated_cost_usd=0.0,
            )

        root = self._resolve_root(ctx)
        endpoint = root if root.endswith("/audio/transcriptions") else f"{root}/audio/transcriptions"
        audio_format, clean_mime, clean_filename = _resolve_audio_format_and_mime(filename, mime_type)

        json_payload: dict[str, Any] = {
            "model": model,
            "input_audio": {
                "data": base64.b64encode(audio_bytes).decode("ascii"),
                "format": audio_format,
            },
        }
        if language and language.strip():
            json_payload["language"] = language.strip()
        if prompt and prompt.strip():
            json_payload["prompt"] = prompt.strip()

        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                endpoint,
                headers=self._build_headers(ctx, json_content=True),
                json=json_payload,
            )
            if resp.status_code in (400, 415, 422):
                form_data: dict[str, str] = {"model": model}
                if language and language.strip():
                    form_data["language"] = language.strip()
                if prompt and prompt.strip():
                    form_data["prompt"] = prompt.strip()
                resp = await client.post(
                    endpoint,
                    headers=self._build_headers(ctx, json_content=False),
                    data=form_data,
                    files={"file": (clean_filename, audio_bytes, clean_mime)},
                )

        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro ao transcrever áudio em {self.label} ({resp.status_code}): {resp.text[:300]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        data = resp.json()
        text_out = str(data.get("text") or "").strip()
        if not text_out:
            raise AppException(
                message=f"Transcrição vazia retornada por {self.label}.",
                status_code=502,
                code="AI_PROVIDER_EMPTY_RESPONSE",
            )
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        raw_seconds = usage.get("seconds") if usage.get("seconds") is not None else data.get("duration")
        raw_cost = usage.get("cost") if usage.get("cost") is not None else data.get("cost")
        return TranscriptionResult(
            text=text_out,
            audio_seconds=_safe_float(raw_seconds),
            language=str(data.get("language") or language or "").strip() or None,
            estimated_cost_usd=_safe_float(raw_cost),
        )


class GroqDriver(OpenAiCompatibleDriver):
    slug: ProviderSlugLiteral = "groq"
    label: str = "Groq Cloud"
    description: str = "Inferência ultrarrápida para LLMs (Llama, Qwen) e Whisper (`whisper-large-v3-turbo`) para áudio."
    default_base_url: str | None = "https://api.groq.com/openai/v1"
    requires_base_url: bool = False
    supports_model_discovery: bool = True
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = (
        "chat",
        "audio_transcription",
        "fast_task",
    )

    def _demo_models(self) -> list[DiscoveredModel]:
        return [
            DiscoveredModel(
                model_id="whisper-large-v3-turbo",
                display_name="Whisper Large v3 Turbo",
                capabilities=["audio_transcription"],
                context_window=None,
            ),
            DiscoveredModel(
                model_id="whisper-large-v3",
                display_name="Whisper Large v3",
                capabilities=["audio_transcription"],
                context_window=None,
            ),
            DiscoveredModel(
                model_id="llama-3.3-70b-versatile",
                display_name="Llama 3.3 70B Versatile",
                capabilities=["chat"],
                context_window=128000,
            ),
            DiscoveredModel(
                model_id="llama-3.1-8b-instant",
                display_name="Llama 3.1 8B Instant",
                capabilities=["chat", "fast_task"],
                context_window=128000,
            ),
        ]


class OpenAiDriver(OpenAiCompatibleDriver):
    slug: ProviderSlugLiteral = "openai"
    label: str = "OpenAI (Oficial)"
    description: str = "API oficial OpenAI para modelos GPT, Whisper (`whisper-1`) e Embeddings."
    default_base_url: str | None = "https://api.openai.com/v1"
    requires_base_url: bool = False
    supports_model_discovery: bool = True
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = (
        "chat",
        "audio_transcription",
        "fast_task",
        "embeddings",
    )

    def _demo_models(self) -> list[DiscoveredModel]:
        return [
            DiscoveredModel(
                model_id="gpt-4o-mini",
                display_name="GPT-4o Mini",
                capabilities=["chat", "fast_task"],
                context_window=128000,
            ),
            DiscoveredModel(
                model_id="gpt-4o",
                display_name="GPT-4o",
                capabilities=["chat"],
                context_window=128000,
            ),
            DiscoveredModel(
                model_id="whisper-1",
                display_name="Whisper 1",
                capabilities=["audio_transcription"],
                context_window=None,
            ),
            DiscoveredModel(
                model_id="text-embedding-3-small",
                display_name="Text Embedding 3 Small",
                capabilities=["embeddings"],
                context_window=8191,
            ),
        ]


class GeminiDriver:
    slug: ProviderSlugLiteral = "gemini"
    label: str = "Google Gemini"
    description: str = "Google AI Studio (`generativelanguage.googleapis.com`) para Gemini Flash e Pro."
    default_base_url: str | None = "https://generativelanguage.googleapis.com/v1beta"
    requires_base_url: bool = False
    supports_model_discovery: bool = True
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = ("chat", "fast_task")

    async def list_models(self, ctx: DriverContext) -> list[DiscoveredModel]:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message="Falha simulada ao listar modelos Gemini.",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            return [
                DiscoveredModel(
                    model_id="gemini-2.5-flash",
                    display_name="Gemini 2.5 Flash",
                    capabilities=["chat", "fast_task"],
                    context_window=1048576,
                ),
                DiscoveredModel(
                    model_id="gemini-2.5-pro",
                    display_name="Gemini 2.5 Pro",
                    capabilities=["chat"],
                    context_window=1048576,
                ),
            ]
        root = (ctx.base_url or self.default_base_url or "").rstrip("/")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(f"{root}/models", params={"key": ctx.api_key.strip()})
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro ao listar modelos Google Gemini ({resp.status_code}): {resp.text[:250]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        items = resp.json().get("models") or []
        out: list[DiscoveredModel] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("name") or "").removeprefix("models/").strip()
            if not raw_name:
                continue
            methods = item.get("supportedGenerationMethods") or []
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            out.append(
                DiscoveredModel(
                    model_id=raw_name,
                    display_name=str(item.get("displayName") or raw_name),
                    capabilities=_classify_model_capabilities(raw_name),
                    context_window=_safe_int(item.get("inputTokenLimit")),
                )
            )
        return out

    async def chat_complete(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ChatCompletionResult:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada na API Google Gemini ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "Olá")
            reply = (
                f"**[Resposta Simulada — GEMINI · `{model}`]**\n\n"
                f"Recebi sua mensagem: *\"{last_user[:240]}\"*."
            )
            p_tok = _estimate_tokens((system_prompt or "") + " " + last_user)
            c_tok = _estimate_tokens(reply)
            return ChatCompletionResult(
                content=reply,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=p_tok + c_tok,
            )

        clean_model = model.removeprefix("models/").strip()
        root = (ctx.base_url or self.default_base_url or "").rstrip("/")
        endpoint = f"{root}/models/{clean_model}:generateContent"
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": [{"text": m.get("content", "")}],
            }
            for m in messages
        ]
        gen_cfg: dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None and max_tokens > 0:
            gen_cfg["maxOutputTokens"] = max_tokens
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        if system_prompt and system_prompt.strip():
            body["systemInstruction"] = {"parts": [{"text": system_prompt.strip()}]}

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                endpoint,
                params={"key": ctx.api_key.strip()},
                headers={"Content-Type": "application/json"},
                json=body,
            )
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro na API Google Gemini ({resp.status_code}): {resp.text[:300]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise AppException(
                message="Resposta sem candidatos retornada pelo Google Gemini.",
                status_code=502,
                code="AI_PROVIDER_EMPTY_RESPONSE",
            )
        parts = candidates[0].get("content", {}).get("parts") or []
        text_out = "\n".join(str(p.get("text", "")) for p in parts if "text" in p).strip() or "(Sem texto)"
        usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        p_tok = _safe_int(usage.get("promptTokenCount")) or 0
        c_tok = _safe_int(usage.get("candidatesTokenCount")) or 0
        t_tok = _safe_int(usage.get("totalTokenCount")) or (p_tok + c_tok)
        return ChatCompletionResult(
            content=text_out,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=t_tok,
        )

    async def chat_stream(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatStreamChunk]:
        res = await self.chat_complete(
            ctx,
            model,
            messages,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        words = res.content.split(" ")
        step = max(1, min(4, len(words) // 4 or 1))
        for idx in range(0, len(words), step):
            chunk_str = " ".join(words[idx : idx + step])
            if idx + step < len(words):
                chunk_str += " "
            yield ChatStreamChunk(delta=chunk_str)
        yield ChatStreamChunk(
            delta="",
            is_final=True,
            prompt_tokens=res.prompt_tokens,
            completion_tokens=res.completion_tokens,
            total_tokens=res.total_tokens,
            estimated_cost_usd=res.estimated_cost_usd,
        )

    async def transcribe_audio(
        self,
        _ctx: DriverContext,
        _model: str,
        _audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        _ = (filename, mime_type, language, prompt)
        raise AppException(
            message="Driver Gemini não suporta transcrição Whisper. Utilize Groq ou OpenAI para `audio_transcription`.",
            status_code=400,
            code="AI_CAPABILITY_NOT_SUPPORTED",
        )


class AnthropicDriver:
    slug: ProviderSlugLiteral = "anthropic"
    label: str = "Anthropic Claude"
    description: str = "API oficial Anthropic (`api.anthropic.com`) para Claude Sonnet, Opus e Haiku."
    default_base_url: str | None = "https://api.anthropic.com/v1"
    requires_base_url: bool = False
    supports_model_discovery: bool = False
    supported_capabilities: tuple[AiCapabilityLiteral, ...] = ("chat", "fast_task")

    async def list_models(self, ctx: DriverContext) -> list[DiscoveredModel]:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message="Falha simulada ao validar Anthropic Claude.",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        return [
            DiscoveredModel(
                model_id="claude-3-5-sonnet-latest",
                display_name="Claude 3.5 Sonnet",
                capabilities=["chat"],
                context_window=200000,
            ),
            DiscoveredModel(
                model_id="claude-3-5-haiku-latest",
                display_name="Claude 3.5 Haiku",
                capabilities=["chat", "fast_task"],
                context_window=200000,
            ),
        ]

    async def chat_complete(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> ChatCompletionResult:
        if is_simulated_failure_key(ctx.api_key):
            raise AppException(
                message=f"Falha simulada na API Anthropic ({model}).",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        if is_demo_key(ctx.api_key):
            last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "Olá")
            reply = (
                f"**[Resposta Simulada — ANTHROPIC · `{model}`]**\n\n"
                f"Recebi sua mensagem: *\"{last_user[:240]}\"*."
            )
            p_tok = _estimate_tokens((system_prompt or "") + " " + last_user)
            c_tok = _estimate_tokens(reply)
            return ChatCompletionResult(
                content=reply,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=p_tok + c_tok,
            )

        root = (ctx.base_url or self.default_base_url or "").rstrip("/")
        endpoint = root if root.endswith("/messages") else f"{root}/messages"
        anthropic_msgs = [
            {
                "role": "assistant" if m.get("role") == "assistant" else "user",
                "content": m.get("content", ""),
            }
            for m in messages
        ]
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens if max_tokens and max_tokens > 0 else 2048,
            "messages": anthropic_msgs,
            "temperature": temperature,
        }
        if system_prompt and system_prompt.strip():
            body["system"] = system_prompt.strip()

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                endpoint,
                headers={
                    "x-api-key": ctx.api_key.strip(),
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json=body,
            )
        if resp.status_code >= 400:
            raise AppException(
                message=f"Erro na API Anthropic ({resp.status_code}): {resp.text[:300]}",
                status_code=502,
                code="AI_PROVIDER_ERROR",
            )
        data = resp.json()
        blocks = data.get("content") or []
        text_out = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip() or "(Sem texto)"
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        p_tok = _safe_int(usage.get("input_tokens")) or 0
        c_tok = _safe_int(usage.get("output_tokens")) or 0
        return ChatCompletionResult(
            content=text_out,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=p_tok + c_tok,
        )

    async def chat_stream(
        self,
        ctx: DriverContext,
        model: str,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatStreamChunk]:
        res = await self.chat_complete(
            ctx,
            model,
            messages,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        words = res.content.split(" ")
        step = max(1, min(4, len(words) // 4 or 1))
        for idx in range(0, len(words), step):
            chunk_str = " ".join(words[idx : idx + step])
            if idx + step < len(words):
                chunk_str += " "
            yield ChatStreamChunk(delta=chunk_str)
        yield ChatStreamChunk(
            delta="",
            is_final=True,
            prompt_tokens=res.prompt_tokens,
            completion_tokens=res.completion_tokens,
            total_tokens=res.total_tokens,
            estimated_cost_usd=res.estimated_cost_usd,
        )

    async def transcribe_audio(
        self,
        _ctx: DriverContext,
        _model: str,
        _audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        _ = (filename, mime_type, language, prompt)
        raise AppException(
            message="Driver Anthropic não suporta transcrição de áudio. Configure Groq ou OpenAI para `audio_transcription`.",
            status_code=400,
            code="AI_CAPABILITY_NOT_SUPPORTED",
        )


DRIVER_REGISTRY: dict[ProviderSlugLiteral, AiProviderDriver] = {
    "openrouter": OpenRouterDriver(),
    "groq": GroqDriver(),
    "openai_compatible": OpenAiCompatibleDriver(),
    "openai": OpenAiDriver(),
    "gemini": GeminiDriver(),
    "anthropic": AnthropicDriver(),
}


def get_driver(slug: str) -> AiProviderDriver:
    clean = (slug or "").strip().lower()
    if clean in DRIVER_REGISTRY:
        return DRIVER_REGISTRY[clean]
    raise AppException(
        message=f"Driver de provedor de IA não suportado: '{slug}'.",
        status_code=400,
        code="AI_PROVIDER_DRIVER_NOT_FOUND",
    )


def list_driver_descriptors() -> list[AiDriverInfoResponse]:
    return [
        AiDriverInfoResponse(
            slug=drv.slug,
            label=drv.label,
            description=drv.description,
            default_base_url=drv.default_base_url,
            requires_base_url=drv.requires_base_url,
            supports_model_discovery=drv.supports_model_discovery,
            supported_capabilities=list(drv.supported_capabilities),
        )
        for drv in DRIVER_REGISTRY.values()
    ]
