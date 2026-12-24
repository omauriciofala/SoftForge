import re
import time
import traceback
import uuid
from collections.abc import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from src.core.flight_recorder import (
    generate_incident_id,
    start_flight_recorder,
    stop_flight_recorder,
)
from src.core.i18n.translator import parse_accept_language, set_current_locale
from src.core.logging import logger

SLOW_REQUEST_MS = 1000
# Rotas que transferem binários (download, miniatura, avatar e fotos) demoram naturalmente mais;
# usam limite próprio para que o Flight Recorder registre só lentidão real (decisão ZQW-9ZT).
SLOW_BINARY_REQUEST_MS = 5000
_BINARY_PATH_RE = re.compile(r"/(download|thumbnail|avatars?|photos?|fotos)(/|$)")


def slow_request_threshold_ms(path: str) -> int:
    """Limite de latência (ms) que dispara um incidente SLOW_REQUEST para a rota informada."""
    return SLOW_BINARY_REQUEST_MS if _BINARY_PATH_RE.search(path) else SLOW_REQUEST_MS


class RequestContextMiddleware(BaseHTTPMiddleware):
    """
    Middleware responsável por:
    1. Injetar um Request ID único (Correlation ID) em toda requisição e resposta.
    2. Detectar e definir o idioma da requisição via cabeçalho Accept-Language (i18n).
    3. Calcular o tempo de processamento da requisição (X-Process-Time).
    4. Adicionar Content-Language na resposta HTTP.
    5. Registrar log estruturado de cada chamada HTTP com status e duração.
    6. Operar o Flight Recorder (ring buffer em memória) para captura seletiva de falhas 500 ou requisições lentas (>1000ms).
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:  # type: ignore[type-arg]
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id

        # Inicia o Flight Recorder em memória isolado por requisição
        recorder = start_flight_recorder(request_id)

        # Resolução e injeção de idioma no contexto assíncrono (i18n)
        raw_lang = request.headers.get("Accept-Language")
        locale = parse_accept_language(raw_lang)
        request.state.locale = locale
        set_current_locale(locale)

        # Extração de workspace_id da rota caso presente na URL
        ws_match = re.search(r"/workspaces/([0-9a-fA-F-]{36})", request.url.path)
        if ws_match:
            try:
                request.state.workspace_id = uuid.UUID(ws_match.group(1))
            except ValueError:
                pass

        start_time = time.perf_counter()

        logger.debug(
            f"HTTP {request.method} {request.url.path} iniciado [request_id={request_id}] [locale={locale}]"
        )

        incident_id: str | None = None

        try:
            try:
                response: Response = await call_next(request)
            except Exception as exc:
                duration_ms = (time.perf_counter() - start_time) * 1000

                # Exceções operacionais 4xx de domínio não geram incidente técnico
                from src.core.errors import AppException

                if isinstance(exc, AppException) and exc.status_code < 500:
                    logger.warning(
                        f"HTTP {request.method} {request.url.path} erro operacional {exc.status_code} "
                        f"após {duration_ms:.2f}ms: {exc.message} [request_id={request_id}]"
                    )
                    raise exc

                # Erro 500 ou fatal: ativa flush do Flight Recorder
                incident_id = generate_incident_id()
                request.state.incident_id = incident_id
                tb = traceback.format_exc()

                logger.error(
                    f"HTTP {request.method} {request.url.path} falhou com 500 após {duration_ms:.2f}ms: {exc} "
                    f"[incident_id={incident_id}] [request_id={request_id}]"
                )

                ip_address = (
                    request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                    or (request.client.host if request.client else None)
                )

                incident_data = {
                    "incident_id": incident_id,
                    "request_id": request_id,
                    "incident_type": "EXCEPTION_500",
                    "status_code": 500,
                    "duration_ms": duration_ms,
                    "method": request.method,
                    "path": request.url.path,
                    "error_type": exc.__class__.__name__,
                    "error_message": str(exc),
                    "traceback": tb,
                    "flight_logs": recorder.get_records(),
                    "workspace_id": getattr(request.state, "workspace_id", None),
                    "user_id": getattr(request.state, "user_id", None),
                    "user_email": getattr(request.state, "user_email", None),
                    "ip_address": ip_address,
                    "user_agent": request.headers.get("user-agent"),
                }
                try:
                    from src.slices.audit.service import record_incident_async

                    await record_incident_async(incident_data)
                except Exception as e:
                    logger.error(f"[FlightRecorder] Falha ao despachar incidente em background: {e}")

                raise exc

            duration_ms = (time.perf_counter() - start_time) * 1000
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Process-Time"] = f"{duration_ms:.2f}ms"
            response.headers["Content-Language"] = locale

            incident_id = getattr(request.state, "incident_id", None)
            ip_address = (
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else None)
            )

            # Trigger 1: Resposta com código >= 500 sem incident_id prévio
            if response.status_code >= 500 and not incident_id:
                incident_id = generate_incident_id()
                request.state.incident_id = incident_id
                incident_data = {
                    "incident_id": incident_id,
                    "request_id": request_id,
                    "incident_type": "EXCEPTION_500",
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "method": request.method,
                    "path": request.url.path,
                    "error_type": "Http500Response",
                    "error_message": f"Servidor retornou status HTTP {response.status_code}",
                    "traceback": None,
                    "flight_logs": recorder.get_records(),
                    "workspace_id": getattr(request.state, "workspace_id", None),
                    "user_id": getattr(request.state, "user_id", None),
                    "user_email": getattr(request.state, "user_email", None),
                    "ip_address": ip_address,
                    "user_agent": request.headers.get("user-agent"),
                }
                try:
                    from src.slices.audit.service import record_incident_async

                    await record_incident_async(incident_data)
                except Exception as e:
                    logger.error(f"[FlightRecorder] Falha ao gravar incidente 500: {e}")

            # Trigger 2: Requisição lenta (>1000ms; >5000ms em rotas de binários)
            # Probes sintéticos de healthcheck (/health) são excluídos do gatilho SLOW_REQUEST
            # para evitar falsos alertas em cold-start pós-deploy (erros >= 500 continuam no Trigger 1).
            elif (
                duration_ms > (threshold_ms := slow_request_threshold_ms(request.url.path))
                and not incident_id
                and request.url.path != "/health"
            ):
                incident_id = generate_incident_id()
                request.state.incident_id = incident_id
                incident_data = {
                    "incident_id": incident_id,
                    "request_id": request_id,
                    "incident_type": "SLOW_REQUEST",
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "method": request.method,
                    "path": request.url.path,
                    "error_type": "SlowRequestWarning",
                    "error_message": f"Latência de {duration_ms:.2f}ms ultrapassou limite operacional de {threshold_ms}ms",
                    "traceback": None,
                    "flight_logs": recorder.get_records(),
                    "workspace_id": getattr(request.state, "workspace_id", None),
                    "user_id": getattr(request.state, "user_id", None),
                    "user_email": getattr(request.state, "user_email", None),
                    "ip_address": ip_address,
                    "user_agent": request.headers.get("user-agent"),
                }
                try:
                    from src.slices.audit.service import record_incident_async

                    await record_incident_async(incident_data)
                except Exception as e:
                    logger.error(f"[FlightRecorder] Falha ao gravar incidente de lentidão: {e}")

            if incident_id:
                response.headers["X-Incident-ID"] = incident_id

            log_level = "info" if response.status_code < 400 else "warning"
            if response.status_code >= 500:
                log_level = "error"

            extra_info = f" [incident_id={incident_id}]" if incident_id else ""
            getattr(logger, log_level)(
                f"HTTP {request.method} {request.url.path} concluído com {response.status_code} "
                f"em {duration_ms:.2f}ms [request_id={request_id}] [locale={locale}]{extra_info}"
            )

            return response
        finally:
            stop_flight_recorder()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Middleware responsável por injetar cabeçalhos defensivos padrão em todas as respostas HTTP (OWASP API8):
    - X-Content-Type-Options: Previne MIME-sniffing
    - X-Frame-Options: Previne Clickjacking (DENY)
    - Referrer-Policy: Previne vazamento de URLs internas em requisições cross-origin
    - Permissions-Policy: Desativa APIs desnecessárias no navegador (câmera, microfone, geolocalização)
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:  # type: ignore[type-arg]
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(self)"
        return response

