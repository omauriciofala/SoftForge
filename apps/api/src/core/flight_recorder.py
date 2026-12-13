import re
import secrets
from collections import deque
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

# Padrões sensíveis para sanitização estrita (OWASP & LGPD/GDPR)
SENSITIVE_KEY_PATTERNS = [
    re.compile(r"pass(word)?", re.IGNORECASE),
    re.compile(r"token", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"auth(orization)?", re.IGNORECASE),
    re.compile(r"api[-_]?key", re.IGNORECASE),
    re.compile(r"access[-_]?token", re.IGNORECASE),
    re.compile(r"refresh[-_]?token", re.IGNORECASE),
    re.compile(r"credit[-_]?card", re.IGNORECASE),
    re.compile(r"cvv", re.IGNORECASE),
    re.compile(r"private[-_]?key", re.IGNORECASE),
    re.compile(r"cookie", re.IGNORECASE),
]

BEARER_PATTERN = re.compile(r"Bearer\s+([A-Za-z0-9\-_\.=]+)", re.IGNORECASE)
SF_API_KEY_PATTERN = re.compile(r"\bsf_(?:live|test)_[A-Za-z0-9_\-]{6,}\b")
X_API_KEY_HEADER_PATTERN = re.compile(r"(X-API-Key\s*[:=]\s*)([^\s,;\"']+)", re.IGNORECASE)


def sanitize_data(data: Any, depth: int = 0, max_depth: int = 5) -> Any:
    """Sanitiza recursivamente dicionários, listas e strings mascarando dados sensíveis."""
    if depth > max_depth:
        return "[MAX_DEPTH]"

    if isinstance(data, dict):
        sanitized = {}
        for key, value in data.items():
            key_str = str(key)
            if any(pattern.search(key_str) for pattern in SENSITIVE_KEY_PATTERNS):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = sanitize_data(value, depth + 1, max_depth)
        return sanitized

    if isinstance(data, list | tuple):
        return [sanitize_data(item, depth + 1, max_depth) for item in data]

    if isinstance(data, str):
        # Mascara tokens Bearer e chaves de API SoftForge em strings/headers
        cleaned = BEARER_PATTERN.sub("Bearer [REDACTED]", data)
        cleaned = SF_API_KEY_PATTERN.sub("sf_[REDACTED]", cleaned)
        cleaned = X_API_KEY_HEADER_PATTERN.sub(r"\1[REDACTED]", cleaned)
        return cleaned

    return data


class FlightRecorder:
    """Ring buffer circular em memória por requisição (Task/Thread-safe via ContextVar).
    Armazena em buffer os últimos N eventos de log antes de descartar ou despejar em incidente.
    """

    def __init__(self, request_id: str, capacity: int = 50) -> None:
        self.request_id = request_id
        self.capacity = capacity
        self.buffer: deque[dict[str, Any]] = deque(maxlen=capacity)
        self.created_at = datetime.now(UTC)

    def record(self, level: str, message: str, module: str = "", line: int = 0) -> None:
        """Adiciona um registro de log no ring buffer sanitizando seu conteúdo."""
        sanitized_msg = sanitize_data(message)
        self.buffer.append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": level,
                "message": sanitized_msg,
                "module": module,
                "line": line,
            }
        )

    def get_records(self) -> list[dict[str, Any]]:
        """Retorna todos os logs armazenados no ring buffer em ordem cronológica."""
        return list(self.buffer)

    def clear(self) -> None:
        """Limpa o buffer da memória."""
        self.buffer.clear()


# Variável de contexto assíncrono para garantir isolamento estrito entre requisições concorrentes
_current_flight_recorder: ContextVar[FlightRecorder | None] = ContextVar(
    "current_flight_recorder", default=None
)


def start_flight_recorder(request_id: str, capacity: int = 50) -> FlightRecorder:
    """Inicializa um FlightRecorder isolado para a requisição corrente."""
    recorder = FlightRecorder(request_id=request_id, capacity=capacity)
    _current_flight_recorder.set(recorder)
    return recorder


def get_current_flight_recorder() -> FlightRecorder | None:
    """Retorna o FlightRecorder da requisição atual se ativo."""
    return _current_flight_recorder.get()


def stop_flight_recorder() -> None:
    """Encerra e descarta o FlightRecorder da requisição atual."""
    recorder = _current_flight_recorder.get()
    if recorder:
        recorder.clear()
    _current_flight_recorder.set(None)


def generate_incident_id() -> str:
    """Gera um identificador legível e único para o incidente no formato INC-YYYYMMDD-XXXXXXXX."""
    date_part = datetime.now(UTC).strftime("%Y%m%d")
    random_part = secrets.token_hex(4).upper()
    return f"INC-{date_part}-{random_part}"

