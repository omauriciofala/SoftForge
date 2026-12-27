import tomllib
from importlib import metadata
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Valores públicos (defaults, .env.example) que nunca podem chegar à produção.
_KNOWN_INSECURE_SECRETS = {
    "dev-insecure-secret-key-32-chars-minimum!",
    "change-this-ultra-secure-secret-key-in-production-min-32-chars",
    "whatsapp-webhook-secret-dev",
}
_MIN_SECRET_LENGTH = 32
_PRODUCTION_DATABASE_NAME = "softforge_db"
_DEFAULT_FALLBACK_VERSION = "1.0.0"
_PYPROJECT_PATH = Path(__file__).resolve().parent.parent / "pyproject.toml"


def _normalize_version(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) >= 2 and cleaned[0] in ("v", "V") and cleaned[1].isdigit():
        cleaned = cleaned[1:]
    return cleaned or None


def _read_package_version() -> str:
    try:
        if _PYPROJECT_PATH.is_file():
            data = tomllib.loads(_PYPROJECT_PATH.read_text(encoding="utf-8"))
            project = data.get("project")
            if isinstance(project, dict):
                version = project.get("version")
                if isinstance(version, str):
                    normalized = _normalize_version(version)
                    if normalized:
                        return normalized
    except (OSError, tomllib.TOMLDecodeError):
        pass

    try:
        normalized = _normalize_version(metadata.version("softforge-api"))
        if normalized:
            return normalized
    except metadata.PackageNotFoundError:
        pass

    return _DEFAULT_FALLBACK_VERSION


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Ambiente
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    # Flag da stack de desenvolvimento, fixa em docker/compose.dev.yml. Libera a entrada sem senha.
    SOFTFORGE_STACK: Literal["", "development"] = ""
    DEBUG: bool = True

    # Servidor
    PROJECT_NAME: str = "SoftForge API"
    APP_VERSION: str = ""
    VERSION: str = ""
    API_V1_STR: str = "/api/v1"
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000

    # Segurança & JWT
    SECRET_KEY: str = "dev-insecure-secret-key-32-chars-minimum!"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    AUTH_COOKIE_DOMAIN: str | None = None

    # Banco de Dados
    POSTGRES_USER: str = "softforge"
    POSTGRES_PASSWORD: str = "softforge_secret"
    POSTGRES_DB: str = "softforge_db"
    DATABASE_URL: str = (
        "postgresql+asyncpg://softforge:softforge_secret@localhost:5432/softforge_db"
    )
    # Pool por processo (API e Worker). Rajadas de mídia esgotavam o padrão 5+10 (ZQW-9ZT).
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # CORS & Frontend
    FRONTEND_URL: str = "http://localhost:5173"
    SERVE_SPA: bool = False
    WEB_DIST_DIR: str = "/app/web_dist"
    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # OAuth2 Social Login
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""
    # Hosts que podem receber o retorno do login social, separados por vírgula. Um item com ponto na
    # frente (".exemplo.com") vale para o domínio e seus subdomínios e também delimita o cookie de sessão.
    OAUTH_ALLOWED_RETURN_HOSTS: str = ""

    # Conta Azul API v2 (ToolBox)
    CONTA_AZUL_CLIENT_ID: str = ""
    CONTA_AZUL_CLIENT_SECRET: str = ""
    CONTA_AZUL_AUTH_URL: str = "https://login.contaazul.com/#/oauth/authorize"
    CONTA_AZUL_TOKEN_URL: str = "https://api-v2.contaazul.com/oauth/token"
    CONTA_AZUL_API_BASE_URL: str = "https://api-v2.contaazul.com"
    CONTA_AZUL_OAUTH_SCOPES: str = "openid profile aws.cognito.signin.user.admin"

    # Redis & Background Workers (Arq)
    REDIS_URL: str = "redis://localhost:6379/0"
    WORKER_BURST: bool = False

    # Storage & Uploads
    STORAGE_BACKEND: Literal["local", "s3", "minio"] = "local"
    STORAGE_LOCAL_DIR: str = "uploads"
    STORAGE_HOST_PATH: str = ""
    REPO_ROOT: str = "/var/repo"
    MAX_UPLOAD_SIZE_MB: int = 25
    S3_BUCKET_NAME: str = "softforge-uploads"
    S3_REGION: str = "us-east-1"
    S3_ENDPOINT_URL: str | None = None
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    STORAGE_CLOUD_ENABLED: bool = False
    STORAGE_CLOUD_PROVIDER: str = "rclone_gdrive"
    STORAGE_CLOUD_RCLONE_RC_URL: str = "http://host.docker.internal:9130"
    STORAGE_CLOUD_RCLONE_RC_USER: str = ""
    STORAGE_CLOUD_RCLONE_RC_PASS: str = ""
    STORAGE_CLOUD_REMOTE_BASE: str = "gdrive:SoftForge/Arquivos"
    STORAGE_CLOUD_RETENTION_DAYS: int = 60

    # Temas & Multi-Frontends
    THEMES_DIR: str = "themes"

    # WhatsApp Gateway (whatsmeow microservice)
    WHATSAPP_GATEWAY_URL: str = "http://127.0.0.1:8085"
    WHATSAPP_WEBHOOK_SECRET: str = "whatsapp-webhook-secret-dev"

    # Stalwart Mail Server (JMAP + Admin API + SMTP Local)
    STALWART_BASE_URL: str = "http://host.docker.internal:18080"
    STALWART_ADMIN_USER: str = ""
    STALWART_ADMIN_PASSWORD: str = ""
    STALWART_SMTP_HOST: str = ""
    STALWART_SMTP_PORT: int = 465
    STALWART_SMTP_SECURITY: str = "ssl"

    # DevTasks — Despacho Automático Opt-In (Kill Switch Global)
    SOFTFORGE_AUTO_DISPATCH_ENABLED: bool = True

    # Logging
    LOG_LEVEL: str = "DEBUG"
    LOG_FORMAT: Literal["colored", "json"] = "colored"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def default_domain(self) -> str:
        """Domínio desta instalação, tirado de `FRONTEND_URL`."""
        return (urlsplit(self.FRONTEND_URL).hostname or "localhost").lower()

    @property
    def email_domain(self) -> str:
        """Domínio para e-mails gerados pelo sistema; `example.com` quando a instalação é local."""
        return self.default_domain if "." in self.default_domain.strip(".0123456789") else "example.com"

    @property
    def oauth_return_domains(self) -> list[str]:
        """Itens de `OAUTH_ALLOWED_RETURN_HOSTS` que valem para um domínio inteiro (começam com ponto)."""
        items = (item.strip().lower() for item in self.OAUTH_ALLOWED_RETURN_HOSTS.split(","))
        return [item for item in items if len(item) > 1 and item.startswith(".")]

    @property
    def is_dev_stack(self) -> bool:
        return self.SOFTFORGE_STACK == "development"

    @model_validator(mode="after")
    def _resolve_version(self) -> Self:
        """Resolve a versão efetiva: APP_VERSION -> VERSION -> pyproject.toml/metadata -> 1.0.0."""
        self.VERSION = (
            _normalize_version(self.APP_VERSION)
            or _normalize_version(self.VERSION)
            or _read_package_version()
        )
        return self

    @model_validator(mode="after")
    def _reject_dev_stack_outside_development(self) -> Self:
        """Impede que a entrada sem senha seja ligada em produção ou sobre o banco de produção."""
        if not self.is_dev_stack:
            return self
        if self.ENVIRONMENT != "development":
            raise ValueError(
                f"SOFTFORGE_STACK=development não pode ser usada com ENVIRONMENT={self.ENVIRONMENT}"
            )
        if urlsplit(self.DATABASE_URL).path.lstrip("/") == _PRODUCTION_DATABASE_NAME:
            raise ValueError(
                "SOFTFORGE_STACK=development não pode usar o banco de produção "
                f"({_PRODUCTION_DATABASE_NAME})"
            )
        return self

    @model_validator(mode="after")
    def _reject_insecure_production_config(self) -> Self:
        """Reconcilia DATABASE_URL com POSTGRES_PASSWORD de env_file e bloqueia segredos inseguros em produção.

        A presença da senha padrão é detectada ANTES da reconciliação para que produção seja
        rejeitada mesmo quando POSTGRES_PASSWORD do ambiente substituiria o placeholder.
        """
        uses_default_db_password = ":softforge_secret@" in self.DATABASE_URL
        if (
            uses_default_db_password
            and self.POSTGRES_PASSWORD
            and self.POSTGRES_PASSWORD != "softforge_secret"
        ):
            self.DATABASE_URL = self.DATABASE_URL.replace(
                ":softforge_secret@",
                f":{self.POSTGRES_PASSWORD}@",
                1,
            )

        if not self.is_production:
            return self

        problems: list[str] = []
        for name in ("SECRET_KEY", "WHATSAPP_WEBHOOK_SECRET"):
            value: str = getattr(self, name)
            if value in _KNOWN_INSECURE_SECRETS or "insecure" in value.lower():
                problems.append(f"{name} usa um valor público/de desenvolvimento")
            elif len(value) < _MIN_SECRET_LENGTH:
                problems.append(f"{name} tem menos de {_MIN_SECRET_LENGTH} caracteres")
        if self.DEBUG:
            problems.append("DEBUG deve ser false")
        if self.LOG_LEVEL.upper() == "DEBUG":
            problems.append("LOG_LEVEL não pode ser DEBUG")
        if uses_default_db_password:
            problems.append("DATABASE_URL usa a senha padrão do Postgres")

        if problems:
            raise ValueError(
                "Configuração insegura para ENVIRONMENT=production: "
                + "; ".join(problems)
                + ". Gere segredos com: openssl rand -hex 32"
            )
        return self


settings = Settings()
