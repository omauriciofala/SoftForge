import os
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import src.core.database as core_db
from src.core.database import Base, discover_and_import_models, get_db
from src.main import app

# Descobre e importa dinamicamente todos os models de todas as fatias
discover_and_import_models()

# Banco de dados SQLite in-memory por padrão para testes locais ultrarrápidos;
# permite override via TEST_DATABASE_URL (ex: PostgreSQL 16 real no CI).
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite:///:memory:")

_engine_kwargs: dict[str, Any] = {
    "echo": False,
    "future": True,
}
if not TEST_DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["poolclass"] = pool.NullPool

test_engine = create_async_engine(
    TEST_DATABASE_URL,
    **_engine_kwargs,
)

TestingSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# Garante que módulos que usam AsyncSessionLocal diretamente (como MCP server) usem o banco de teste
core_db.engine = test_engine
core_db.AsyncSessionLocal = TestingSessionLocal
try:
    import src.slices.dev_tasks.mcp as dev_tasks_mcp

    dev_tasks_mcp.engine = test_engine
    dev_tasks_mcp.AsyncSessionLocal = TestingSessionLocal
except Exception:
    pass


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_database() -> AsyncGenerator[None, Any]:
    """Cria o schema completo do banco em memória antes dos testes e destrói após a execução."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, Any]:
    """Fornece uma sessão isolada para cada teste."""
    async with TestingSessionLocal() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, Any]:
    """Cliente HTTP assíncrono conectado à aplicação FastAPI com banco mockado."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, Any]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    """Fixture utilitária que registra e autentica um usuário retornando cabeçalho JWT."""
    email = f"fixture_{uuid.uuid4().hex[:8]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Fixture User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest_asyncio.fixture
async def test_workspace(client: AsyncClient, auth_headers: dict[str, str]) -> dict[str, Any]:
    """Fixture utilitária que cria um workspace para o usuário autenticado."""
    res = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace {uuid.uuid4().hex[:6]}"},
        headers=auth_headers,
    )
    return res.json()
