import logging
import re
import sys
from types import FrameType
from typing import Any

from loguru import logger

from src.config import settings

_QUERY_SECRET_RE = re.compile(
    r"([?&](?:token|access_token|refresh_token|apikey|api_key|secret)=)([^&\s\"']+)",
    re.IGNORECASE,
)
_SF_KEY_RE = re.compile(r"\bsf_(?:live|test)_[A-Za-z0-9_\-]{6,}\b")
_BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9\-_\.=]+)", re.IGNORECASE)
_X_API_KEY_RE = re.compile(r"(X-API-Key\s*[:=]\s*)([^\s,;\"']+)", re.IGNORECASE)


def redact_url_query_secrets(text: str) -> str:
    """Mascara tokens sensíveis passados em query string nos logs de acesso HTTP."""
    if not text or ("=" not in text):
        return text
    return _QUERY_SECRET_RE.sub(r"\1[REDACTED]", text)


def redact_secrets(text: str) -> str:
    """Mascara chaves de API SoftForge (`sf_live_*`), headers Bearer/X-API-Key e query strings sensíveis."""
    if not text:
        return text
    cleaned = redact_url_query_secrets(text)
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _X_API_KEY_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _SF_KEY_RE.sub("sf_[REDACTED]", cleaned)
    return cleaned


def _redact_log_record(record: Any) -> None:
    msg = record.get("message")
    if isinstance(msg, str):
        record["message"] = redact_secrets(msg)


class InterceptHandler(logging.Handler):
    """Intercepta logs da biblioteca padrão do Python e redireciona para o Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        level: str | int
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame: FrameType | None = logging.currentframe()
        depth = 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        safe_msg = redact_secrets(record.getMessage())
        logger.opt(depth=depth, exception=record.exc_info).log(level, safe_msg)


def setup_logging() -> None:
    """Configura o sistema de logging do projeto."""
    # Remove handlers padrão e registra patcher global de redação de segredos
    logger.remove()
    logger.configure(patcher=_redact_log_record)

    if settings.LOG_FORMAT == "json":
        # Formato JSON para produção (fácil de analisar por agentes e ferramentas)
        logger.add(
            sys.stdout,
            level=settings.LOG_LEVEL,
            serialize=True,
            enqueue=True,
            backtrace=True,
            diagnose=False,
        )
    else:
        # Formato colorido para desenvolvimento local
        log_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        )
        logger.add(
            sys.stdout,
            level=settings.LOG_LEVEL,
            format=log_format,
            colorize=True,
            enqueue=True,
            backtrace=True,
            diagnose=True,
        )

    # Sink em memória para o Flight Recorder (captura por requisição isolada)
    def flight_recorder_sink(message: Any) -> None:
        from src.core.flight_recorder import get_current_flight_recorder

        recorder = get_current_flight_recorder()
        if recorder is not None:
            record = message.record
            recorder.record(
                level=record["level"].name,
                message=redact_secrets(record["message"]),
                module=record["name"],
                line=record["line"],
            )

    logger.add(flight_recorder_sink, level="DEBUG")

    # Redireciona logs de uvicorn e fastapi
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)
    for uvicorn_logger in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        logging.getLogger(uvicorn_logger).handlers = [InterceptHandler()]
        logging.getLogger(uvicorn_logger).propagate = False


__all__ = ["logger", "redact_secrets", "setup_logging"]
