import hashlib
import secrets


def hash_api_key(raw_key: str) -> str:
    """Calcula o hash seguro SHA-256 da chave de API em texto puro."""
    return hashlib.sha256(raw_key.strip().encode()).hexdigest()


def generate_api_key(prefix: str = "sf_live_") -> tuple[str, str, str]:
    """
    Gera uma chave de API criptograficamente segura.

    Retorna uma tupla contendo:
    - raw_key: chave em texto puro (exibida apenas uma vez ao usuário)
    - key_prefix: identificador mascarado para exibição e conferência
    - hashed_key: hash SHA-256 para persistência segura no banco
    """
    token_entropy = secrets.token_urlsafe(32)
    raw_key = f"{prefix}{token_entropy}"
    key_prefix = f"{raw_key[:12]}...{raw_key[-4:]}"
    hashed_key = hash_api_key(raw_key)
    return raw_key, key_prefix, hashed_key


def has_required_scope(granted_scopes: list[str], required_scope: str) -> bool:
    """
    Valida se os escopos atribuídos à chave de API atendem ao escopo exigido.

    Suporta:
    - Escopo universal: '*'
    - Correspondência exata: 'projects:read' == 'projects:read'
    - Correspondência com curinga de namespace: 'projects:*' satisfaz 'projects:read' e 'projects:write'
    """
    if "*" in granted_scopes:
        return True

    if required_scope in granted_scopes:
        return True

    for scope in granted_scopes:
        if scope.endswith(":*"):
            namespace = scope[:-2]
            if required_scope.startswith(f"{namespace}:"):
                return True

    return False


def has_slice_scope(granted_scopes: list[str] | None, slice_id: str, required_scope: str) -> bool:
    """Valida escopos globais (`*`, `admin`, `read`, `write`) e por fatia (`financas:read`, `financas:*`)."""
    scopes = {str(s).strip().lower() for s in (granted_scopes or []) if str(s).strip()}
    req = required_scope.strip().lower()
    sl = slice_id.strip().lower()
    return bool(scopes & {"*", "admin", req, f"*:{req}", f"{sl}:{req}", f"{sl}:*"})


_API_PREFIX = "/api/v1/"
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Segmentos de rota cujo nome difere do `slice_id` usado nos escopos.
_SEGMENT_TO_SLICE = {
    "api_keys": "apikeys",
    "solicitations": "dev_tasks",
    "audit_logs": "audit",
    "incidents": "audit",
    "observer": "audit",
    "features": "feature_flags",
    "theme": "themes",
    "tenant_profile": "themes",
    "ai_prompts": "ai_assistants",
    "members": "workspaces",
    "roles": "workspaces",
    "invites": "workspaces",
    "accept": "workspaces",
    "session_tabs": "workspaces",
    "slices": "workspaces",
    "users": "storage",
    "s": "storage",
}


def resolve_request_slice(path: str) -> str:
    """Identifica a fatia de uma rota (`/api/v1/workspaces/<id>/dev-tasks/...` -> `dev_tasks`)."""
    relative = path[len(_API_PREFIX) :] if path.startswith(_API_PREFIX) else path
    parts = [part for part in relative.split("/") if part]
    if len(parts) > 2 and parts[0] == "workspaces":
        parts = parts[2:]
    segment = parts[0].lower().replace("-", "_") if parts else ""
    return _SEGMENT_TO_SLICE.get(segment, segment)


def is_request_allowed_by_scopes(granted_scopes: list[str] | None, method: str, path: str) -> bool:
    """Valida se os escopos da chave de API cobrem a fatia e o tipo de acesso da requisição HTTP."""
    slice_id = resolve_request_slice(path)
    if slice_id == "mcp":
        # O servidor MCP usa POST até para leitura e valida o escopo de cada ferramenta.
        return True
    is_read = method.upper() in _READ_METHODS
    if is_read and slice_id in {"auth", "workspaces"} and path.rstrip("/").count("/") <= 4:
        # Identificação do dono da chave e do workspace, necessária a qualquer integração.
        return True
    return has_slice_scope(granted_scopes, slice_id, "read" if is_read else "write")
