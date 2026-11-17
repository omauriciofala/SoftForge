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


def redact_url_query_secrets(text: str) -> str:
    """Mascara tokens sensíveis passados em query string nos logs de acesso HTTP."""
    if not text or ("=" not in text):
        return text
    return _QUERY_SECRET_RE.sub(r"\1[REDACTED]", text)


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

        safe_msg = redact_url_query_secrets(record.getMessage())
        logger.opt(depth=depth, exception=record.exc_info).log(level, safe_msg)


def setup_logging() -> None:
    """Configura o sistema de logging do projeto."""
    # Remove handlers padrão
    logger.remove()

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
                message=record["message"],
                module=record["name"],
                line=record["line"],
            )

    logger.add(flight_recorder_sink, level="DEBUG")

    # Redireciona logs de uvicorn e fastapi
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)
    for uvicorn_logger in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        logging.getLogger(uvicorn_logger).handlers = [InterceptHandler()]
        logging.getLogger(uvicorn_logger).propagate = False


__all__ = ["logger", "setup_logging"]
