from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler as fastapi_http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.core.i18n.translator import get_current_locale, t
from src.core.logging import logger, redact_secrets


class AppException(Exception):
    """Exceção base para erros de domínio de negócio no SoftForge."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "BAD_REQUEST",
        details: Any = None,
        headers: dict[str, str] | None = None,
        message_key: str | None = None,
        message_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details
        self.headers = headers or {}
        self.message_key = message_key
        self.message_kwargs = message_kwargs or {}
        super().__init__(message)


class NotFoundException(AppException):
    def __init__(
        self,
        message: str = "Recurso não encontrado",
        details: Any = None,
        message_key: str | None = None,
        message_kwargs: dict[str, Any] | None = None,
    ) -> None:
        key = message_key or ("errors.not_found" if message == "Recurso não encontrado" else None)
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            details=details,
            message_key=key,
            message_kwargs=message_kwargs,
        )


class UnauthorizedException(AppException):
    def __init__(
        self,
        message: str = "Não autenticado",
        details: Any = None,
        message_key: str | None = None,
        message_kwargs: dict[str, Any] | None = None,
    ) -> None:
        key = message_key or ("errors.unauthorized" if message == "Não autenticado" else None)
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
            details=details,
            message_key=key,
            message_kwargs=message_kwargs,
        )


class ForbiddenException(AppException):
    def __init__(
        self,
        message: str = "Acesso negado para esta operação",
        details: Any = None,
        message_key: str | None = None,
        message_kwargs: dict[str, Any] | None = None,
    ) -> None:
        key = message_key or ("errors.forbidden" if message == "Acesso negado para esta operação" else None)
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
            details=details,
            message_key=key,
            message_kwargs=message_kwargs,
        )


class RateLimitExceededException(AppException):
    def __init__(
        self,
        message: str = "Limite de requisições excedido. Tente novamente mais tarde.",
        retry_after: int = 60,
        details: Any = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMIT_EXCEEDED",
            details=details,
            headers={"Retry-After": str(retry_after)},
        )
        self.retry_after = retry_after


class FeatureFlagDisabledException(AppException):
    def __init__(
        self,
        flag_key: str,
        message: str | None = None,
        details: Any = None,
    ) -> None:
        msg = message or f"A funcionalidade '{flag_key}' está desabilitada para este workspace."
        super().__init__(
            message=msg,
            status_code=status.HTTP_403_FORBIDDEN,
            code="FEATURE_FLAG_DISABLED",
            details=details or {"flag_key": flag_key},
        )
        self.flag_key = flag_key


def _is_mcp_jsonrpc_path(request: Request) -> bool:
    return request.url.path.rstrip("/") == "/api/v1/mcp"


def _mcp_jsonrpc_error_response(
    status_code: int,
    rpc_code: int,
    message: str,
    headers: dict[str, str] | None = None,
    req_id: Any = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": rpc_code,
                "message": redact_secrets(message),
            },
        },
        headers=headers,
        media_type="application/json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Registra manipuladores de exceções globais para respostas JSON padronizadas com suporte a i18n."""

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        locale = getattr(request.state, "locale", None) or get_current_locale()

        # Tradução dinâmica conforme chave explícita ou mapeamento de erros padrão
        message = exc.message
        if exc.message_key:
            message = t(exc.message_key, locale=locale, **exc.message_kwargs)
        elif exc.code == "NOT_FOUND" and exc.message == "Recurso não encontrado":
            message = t("errors.not_found", locale=locale)
        elif exc.code == "UNAUTHORIZED" and exc.message == "Não autenticado":
            message = t("errors.unauthorized", locale=locale)
        elif exc.code == "FORBIDDEN" and exc.message == "Acesso negado para esta operação":
            message = t("errors.forbidden", locale=locale)
        elif exc.code == "RATE_LIMIT_EXCEEDED" and hasattr(exc, "retry_after"):
            message = t("errors.rate_limit_exceeded", locale=locale, retry_after=exc.retry_after)
        elif exc.code == "FEATURE_FLAG_DISABLED" and hasattr(exc, "flag_key"):
            message = t("errors.feature_flag_disabled", locale=locale, flag_key=exc.flag_key)

        response_headers = dict(exc.headers)
        if "Content-Language" not in response_headers:
            response_headers["Content-Language"] = locale
        if request_id and "X-Request-ID" not in response_headers:
            response_headers["X-Request-ID"] = request_id

        if _is_mcp_jsonrpc_path(request):
            rpc_code = -32001 if exc.status_code in (401, 403) else -32602 if exc.status_code == 400 else -32000
            return _mcp_jsonrpc_error_response(
                status_code=exc.status_code,
                rpc_code=rpc_code,
                message=message,
                headers=response_headers,
            )

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.code,
                "message": message,
                "details": exc.details,
                "request_id": request_id,
            },
            headers=response_headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def starlette_http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> Response:
        if _is_mcp_jsonrpc_path(request):
            rpc_code = -32600 if exc.status_code in (400, 405) else -32001 if exc.status_code in (401, 403) else -32000
            return _mcp_jsonrpc_error_response(
                status_code=exc.status_code,
                rpc_code=rpc_code,
                message=str(exc.detail or "Erro HTTP na requisição MCP."),
                headers=dict(exc.headers) if exc.headers else None,
            )
        return await fastapi_http_exception_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        locale = getattr(request.state, "locale", None) or get_current_locale()
        logger.warning(f"Erro de validação na requisição: {exc.errors()} [request_id={request_id}]")

        msg = (
            "Dados de requisição inválidos"
            if locale == "pt-BR"
            else "Invalid request data"
        )

        headers = {
            "Content-Language": locale,
            **({"X-Request-ID": request_id} if request_id else {}),
        }

        if _is_mcp_jsonrpc_path(request):
            return _mcp_jsonrpc_error_response(
                status_code=status.HTTP_400_BAD_REQUEST,
                rpc_code=-32602,
                message=msg,
                headers=headers,
            )

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": "VALIDATION_ERROR",
                "message": msg,
                "details": jsonable_encoder(exc.errors(), custom_encoder={BaseException: str}),
                "request_id": request_id,
            },
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        locale = getattr(request.state, "locale", None) or get_current_locale()
        incident_id = getattr(request.state, "incident_id", None)

        if not incident_id:
            import traceback

            from src.core.flight_recorder import generate_incident_id, get_current_flight_recorder
            from src.slices.audit.service import record_incident_async

            incident_id = generate_incident_id()
            request.state.incident_id = incident_id
            recorder = get_current_flight_recorder()
            flight_logs = recorder.get_records() if recorder else []

            ip_address = (
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else None)
            )

            incident_data = {
                "incident_id": incident_id,
                "request_id": request_id,
                "incident_type": "EXCEPTION_500",
                "status_code": 500,
                "duration_ms": 0.0,
                "method": request.method,
                "path": request.url.path,
                "error_type": exc.__class__.__name__,
                "error_message": str(exc),
                "traceback": traceback.format_exc(),
                "flight_logs": flight_logs,
                "workspace_id": getattr(request.state, "workspace_id", None),
                "user_id": getattr(request.state, "user_id", None),
                "user_email": getattr(request.state, "user_email", None),
                "ip_address": ip_address,
                "user_agent": request.headers.get("user-agent"),
            }
            try:
                await record_incident_async(incident_data)
            except Exception as err:
                logger.error(f"[FlightRecorder] Falha ao registrar incidente global: {err}")

        logger.error(
            f"Erro não tratado (500) na rota {request.method} {request.url.path}: {exc} "
            f"[incident_id={incident_id}] [request_id={request_id}]"
        )

        msg = (
            "Erro interno do servidor. O incidente técnico foi registrado para diagnóstico."
            if locale == "pt-BR"
            else "Internal server error. The technical incident has been recorded for diagnosis."
        )

        headers = {
            "Content-Language": locale,
            "X-Incident-ID": incident_id,
        }
        if request_id:
            headers["X-Request-ID"] = request_id

        if _is_mcp_jsonrpc_path(request):
            return _mcp_jsonrpc_error_response(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                rpc_code=-32603,
                message=msg,
                headers=headers,
            )

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "INTERNAL_SERVER_ERROR",
                "message": msg,
                "incident_id": incident_id,
                "request_id": request_id,
            },
            headers=headers,
        )
