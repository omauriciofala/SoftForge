"""Fail-fast de configuração e resolução determinística da versão da API."""

from importlib import metadata
from pathlib import Path

import pytest
from pydantic import ValidationError

import src.config as config_module
from src.config import Settings, _normalize_version, _read_package_version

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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("v1.2.3", "1.2.3"),
        (" 1.2.3 ", "1.2.3"),
        ("V2.0.0-rc1", "2.0.0-rc1"),
        ("dev", "dev"),
        ("vnext", "vnext"),
        ("", None),
        ("   ", None),
        (None, None),
    ],
)
def test_normalize_version(raw: str | None, expected: str | None) -> None:
    assert _normalize_version(raw) == expected


def test_settings_prefers_app_version_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("VERSION", raising=False)
    monkeypatch.setenv("APP_VERSION", "v1.1.24")
    settings = Settings(_env_file=None, ENVIRONMENT="development")  # type: ignore[call-arg]
    assert settings.VERSION == "1.1.24"


def test_settings_version_precedence_and_blank_app_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("VERSION", raising=False)

    both = Settings(_env_file=None, ENVIRONMENT="development", APP_VERSION="1.2.0", VERSION="0.9.0")  # type: ignore[call-arg]
    assert both.VERSION == "1.2.0"

    fallback_to_version = Settings(_env_file=None, ENVIRONMENT="development", APP_VERSION="   ", VERSION="v0.9.5")  # type: ignore[call-arg]
    assert fallback_to_version.VERSION == "0.9.5"


def test_settings_version_fallback_to_pyproject_when_env_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("VERSION", raising=False)

    settings = Settings(_env_file=None, ENVIRONMENT="development", APP_VERSION="", VERSION="")  # type: ignore[call-arg]
    assert settings.VERSION == _read_package_version()


def test_settings_version_final_fallback_when_pyproject_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("VERSION", raising=False)
    monkeypatch.setattr(config_module, "_PYPROJECT_PATH", tmp_path / "missing-pyproject.toml")

    def _raise_not_found(_name: str) -> str:
        raise metadata.PackageNotFoundError("softforge-api")

    monkeypatch.setattr(config_module.metadata, "version", _raise_not_found)

    settings = Settings(_env_file=None, ENVIRONMENT="development")  # type: ignore[call-arg]
    assert settings.VERSION == "1.0.0"
