import ipaddress
from collections.abc import Callable
from typing import Literal

from fastapi import Request, Response

from src.core.errors import RateLimitExceededException
from src.core.ratelimit.limiter import get_rate_limiter
from src.slices.apikeys.dependencies import get_current_api_key

_TRUSTED_PROXY_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)


def _is_trusted_proxy(ip_str: str) -> bool:
    clean = (ip_str or "").strip()
    if not clean:
        return False
    if clean in ("testclient", "localhost"):
        return True
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    return any(addr in net for net in _TRUSTED_PROXY_NETWORKS)


def get_client_ip(request: Request) -> str:
    """Extrai o IP real do cliente de forma resistente a spoofing de X-Forwarded-For."""
    peer_host = request.client.host if (request.client and request.client.host) else "127.0.0.1"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and _is_trusted_proxy(peer_host):
        valid_ips: list[str] = []
        for raw_part in forwarded.split(","):
            candidate = raw_part.strip()
            if not candidate:
                continue
            try:
                ipaddress.ip_address(candidate)
            except ValueError:
                continue
            valid_ips.append(candidate)
        for candidate in reversed(valid_ips):
            if not _is_trusted_proxy(candidate):
                return candidate
        if valid_ips:
            return valid_ips[-1]
    return peer_host


def check_rate_limit(
    requests: int = 60,
    window_seconds: int = 60,
    by: Literal["ip", "user", "api_key", "auto"] = "auto",
    action: str = "default",
) -> Callable[..., object]:
    """
    Fábrica de dependências FastAPI para aplicar limitação de taxa (Rate Limiting).

    Insere automaticamente cabeçalhos RFC no response:
    - X-RateLimit-Limit
    - X-RateLimit-Remaining
    - X-RateLimit-Reset

    Caso o limite seja excedido, lança RateLimitExceededException (HTTP 429) com Retry-After.
    """

    async def _rate_limiter_dependency(
        request: Request,
        response: Response,
    ) -> None:
        client_ip = get_client_ip(request)
        identifier = f"ip:{client_ip}"

        if by == "ip":
            identifier = f"ip:{client_ip}"
        elif by in ("auto", "api_key"):
            api_key = get_current_api_key()
            if api_key:
                identifier = f"apikey:{api_key.id}"
            elif by == "api_key":
                identifier = f"ip:{client_ip}"

        if by == "auto" and not identifier.startswith("apikey:"):
            # Verifica se há usuário no request state se autenticado anteriormente
            user_id = getattr(request.state, "user_id", None)
            if user_id:
                identifier = f"user:{user_id}"

        rate_key = f"{action}:{identifier}"
        limiter = get_rate_limiter()
        res = await limiter.is_allowed(rate_key, limit=requests, window_seconds=window_seconds)

        # Injeta cabeçalhos no response
        response.headers["X-RateLimit-Limit"] = str(res.limit)
        response.headers["X-RateLimit-Remaining"] = str(res.remaining)
        response.headers["X-RateLimit-Reset"] = str(res.reset_time)

        if not res.allowed:
            raise RateLimitExceededException(
                message=(
                    f"Limite de requisições excedido ({requests} requisições a cada {window_seconds} segundos). "
                    f"Aguarde {res.retry_after} segundos antes de tentar novamente."
                ),
                retry_after=res.retry_after,
            )

    return _rate_limiter_dependency
