import ipaddress

from fastapi import Request, Response

from src.config import settings
from src.slices.auth.schemas import TokenResponse

_COMPOUND_PUBLIC_SUFFIXES = {
    "com.br",
    "org.br",
    "net.br",
    "gov.br",
    "edu.br",
    "co.uk",
    "org.uk",
    "com.au",
    "com.ar",
}

_LOCAL_HOSTNAMES = {"localhost", "test", "testserver"}


def extract_request_host(request: Request) -> str:
    """Extrai o hostname normalizado (sem porta) a partir de X-Forwarded-Host, Host ou URL."""
    raw = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.hostname
        or ""
    )
    first = raw.split(",")[0].strip().lower()
    if not first:
        return ""
    # IPv6 entre colchetes ([::1]:8000)
    if first.startswith("["):
        end_bracket = first.find("]")
        if end_bracket != -1:
            return first[1:end_bracket]
    return first.split(":")[0].strip(".")


def resolve_auth_cookie_domain(request: Request) -> str | None:
    """Resolve o domínio pai compartilhado para cookies HttpOnly entre subdomínios seguros."""
    override = (settings.AUTH_COOKIE_DOMAIN or "").strip().lower()
    if override:
        return override if override.startswith(".") else f".{override}"

    host = extract_request_host(request)
    if not host or host in _LOCAL_HOSTNAMES:
        return None

    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass

    parts = [p for p in host.split(".") if p]
    if len(parts) < 3:
        return None

    # Domínio declarado mais específico primeiro: `.b.exemplo.com` isola seus subdomínios de `.exemplo.com`.
    declared = [d for d in settings.oauth_return_domains if host.endswith(d)]
    if declared:
        return max(declared, key=len)

    tail2 = ".".join(parts[-2:])
    if tail2 in _COMPOUND_PUBLIC_SUFFIXES:
        if len(parts) >= 4:
            return f".{'.'.join(parts[-3:])}"
        return None

    return f".{tail2}"


def is_secure_request(request: Request) -> bool:
    """Indica se a requisição exige cookies com flag Secure (produção ou HTTPS)."""
    forwarded_proto = (
        (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    )
    return (
        settings.is_production
        or forwarded_proto == "https"
        or request.url.scheme == "https"
    )


def use_dev_cookie_names(request: Request) -> bool:
    """Isola nomes de cookies fora de produção quando em subdomínio compartilhado ou host dev."""
    if settings.is_production:
        return False
    host = extract_request_host(request)
    return (
        resolve_auth_cookie_domain(request) is not None
        or host.startswith(("dev-", "dev2-", "dev.", "dev2."))
    )


def get_access_cookie_name(request: Request) -> str:
    """Nome do cookie de access token conforme isolamento prod vs dev."""
    return "sf_dev_access_token" if use_dev_cookie_names(request) else "access_token"


def get_refresh_cookie_name(request: Request) -> str:
    """Nome do cookie de refresh token conforme isolamento prod vs dev."""
    return "sf_dev_refresh_token" if use_dev_cookie_names(request) else "refresh_token"


def read_access_cookie(request: Request) -> str | None:
    """Lê exclusivamente o cookie de access token compatível com o ambiente da requisição."""
    return request.cookies.get(get_access_cookie_name(request))


def read_refresh_cookie(request: Request) -> str | None:
    """Lê exclusivamente o cookie de refresh token compatível com o ambiente da requisição."""
    return request.cookies.get(get_refresh_cookie_name(request))


def set_auth_cookies(
    response: Response,
    request: Request,
    tokens: TokenResponse,
) -> None:
    """Grava cookies HttpOnly de acesso e refresh com escopo cross-subdomain seguro."""
    cookie_domain = resolve_auth_cookie_domain(request)
    is_secure = is_secure_request(request)
    access_key = get_access_cookie_name(request)
    refresh_key = get_refresh_cookie_name(request)

    if cookie_domain is not None:
        # Remove cookies host-only legados para evitar colisão de nomes no navegador
        response.delete_cookie(key=access_key, path="/")
        response.delete_cookie(key=refresh_key, path="/")

    response.set_cookie(
        key=access_key,
        value=tokens.access_token,
        httponly=True,
        secure=is_secure,
        samesite="lax",
        path="/",
        domain=cookie_domain,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        key=refresh_key,
        value=tokens.refresh_token,
        httponly=True,
        secure=is_secure,
        samesite="lax",
        path="/",
        domain=cookie_domain,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
    )


def clear_auth_cookies(response: Response, request: Request) -> None:
    """Limpa cookies HttpOnly tanto no host atual quanto no domínio pai compartilhado."""
    cookie_domain = resolve_auth_cookie_domain(request)
    access_key = get_access_cookie_name(request)
    refresh_key = get_refresh_cookie_name(request)

    response.delete_cookie(key=access_key, path="/")
    response.delete_cookie(key=refresh_key, path="/")
    if cookie_domain is not None:
        response.delete_cookie(key=access_key, path="/", domain=cookie_domain)
        response.delete_cookie(key=refresh_key, path="/", domain=cookie_domain)
