"""Entrada sem senha por papel: só existe na stack de desenvolvimento."""

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import Settings, settings
from src.core.security import get_password_hash
from src.slices.auth.dev_access import DEV_USERS
from src.slices.auth.models import User

SANDBOX_DB = "postgresql+asyncpg://u:p@postgres:5432/softforge_sandbox"


@pytest.fixture
def dev_stack(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SOFTFORGE_STACK", "development")


async def _create_dev_users(session: AsyncSession) -> None:
    for item in DEV_USERS:
        session.add(
            User(
                email=item.email,
                hashed_password=get_password_hash("Sandbox123!"),
                full_name=item.name,
                is_active=True,
            )
        )
    await session.commit()


@pytest.mark.asyncio
async def test_routes_do_not_exist_outside_dev_stack(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SOFTFORGE_STACK", "")
    await _create_dev_users(db_session)
    assert (await client.get("/api/v1/auth/dev/users")).status_code == 404
    res = await client.post("/api/v1/auth/dev/login", json={"role": "owner"})
    assert res.status_code == 404
    assert "access_token" not in res.json()


@pytest.mark.asyncio
@pytest.mark.usefixtures("dev_stack")
async def test_each_role_logs_in_without_password(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _create_dev_users(db_session)
    listed = (await client.get("/api/v1/auth/dev/users")).json()
    assert [item["role"] for item in listed] == ["owner", "admin", "member", "viewer"]
    for item in DEV_USERS:
        res = await client.post("/api/v1/auth/dev/login", json={"role": item.role.value})
        assert res.status_code == 200, res.text
        headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
        me = await client.get("/api/v1/auth/me", headers=headers)
        assert me.json()["email"] == item.email


@pytest.mark.asyncio
@pytest.mark.usefixtures("dev_stack")
async def test_never_creates_missing_user(client: AsyncClient) -> None:
    res = await client.post("/api/v1/auth/dev/login", json={"role": "owner"})
    assert res.status_code == 404


def test_flag_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOFTFORGE_STACK", raising=False)
    assert Settings(_env_file=None).is_dev_stack is False  # type: ignore[call-arg]


@pytest.mark.parametrize("environment", ["production", "staging"])
def test_flag_refuses_other_environments(environment: str) -> None:
    with pytest.raises(ValidationError, match="não pode ser usada com ENVIRONMENT"):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            SOFTFORGE_STACK="development",
            ENVIRONMENT=environment,
            DATABASE_URL=SANDBOX_DB,
        )


def test_flag_refuses_production_database() -> None:
    with pytest.raises(ValidationError, match="banco de produção"):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            SOFTFORGE_STACK="development",
            ENVIRONMENT="development",
            DATABASE_URL="postgresql+asyncpg://u:p@postgres:5432/softforge_db",
        )
