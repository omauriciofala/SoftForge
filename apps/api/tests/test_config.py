"""Fail-fast de configuração: produção não pode iniciar com segredos públicos ou modo debug."""

import pytest
from pydantic import ValidationError

from src.config import Settings

STRONG = "a" * 64

SECURE_PRODUCTION = {
    "ENVIRONMENT": "production",
    "DEBUG": False,
    "LOG_LEVEL": "INFO",
    "SECRET_KEY": STRONG,
    "WHATSAPP_WEBHOOK_SECRET": STRONG,
    "DATABASE_URL": "postgresql+asyncpg://softforge:" + STRONG + "@postgres:5432/softforge_db",
}


def build(**overrides: object) -> Settings:
    return Settings(_env_file=None, **{**SECURE_PRODUCTION, **overrides})  # type: ignore[arg-type]


def test_secure_production_config_boots() -> None:
    assert build().is_production


def test_development_keeps_insecure_defaults() -> None:
    settings = Settings(_env_file=None, ENVIRONMENT="development")  # type: ignore[call-arg]
    assert settings.DEBUG is True


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"SECRET_KEY": "dev-insecure-secret-key-32-chars-minimum!"}, "SECRET_KEY usa um valor público"),
        ({"SECRET_KEY": "change-this-ultra-secure-secret-key-in-production-min-32-chars"}, "SECRET_KEY usa um valor público"),
        ({"SECRET_KEY": "curta"}, "SECRET_KEY tem menos de 32"),
        ({"WHATSAPP_WEBHOOK_SECRET": "whatsapp-webhook-secret-dev"}, "WHATSAPP_WEBHOOK_SECRET usa um valor público"),
        ({"DEBUG": True}, "DEBUG deve ser false"),
        ({"LOG_LEVEL": "debug"}, "LOG_LEVEL não pode ser DEBUG"),
        ({"DATABASE_URL": "postgresql+asyncpg://softforge:softforge_secret@postgres:5432/db"}, "senha padrão do Postgres"),
    ],
)
def test_insecure_production_config_is_rejected(overrides: dict[str, object], expected: str) -> None:
    with pytest.raises(ValidationError, match=expected):
        build(**overrides)
