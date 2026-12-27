import os
import re
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlsplit

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, pool, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Isolamento hermético do ambiente: as env vars do host/container (ENVIRONMENT=staging,
# DEBUG=false, POSTGRES_PASSWORD forte etc.) não podem vazar para o Settings — senão
# os guardrails de config rodam contra produção e o FakeQueue é desativado.
_TEST_HERMETIC_ENV_KEYS = (
    "ENVIRONMENT",
    "SOFTFORGE_STACK",
    "DEBUG",
    "DATABASE_URL",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "SECRET_KEY",
    "WHATSAPP_WEBHOOK_SECRET",
    "LOG_LEVEL",
    "LOG_FORMAT",
    "REDIS_URL",
)
for _key in _TEST_HERMETIC_ENV_KEYS:
    os.environ.pop(_key, None)
# Garante FakeQueueClient offline e diretório de uploads isolado em /tmp durante testes (isolado por worker xdist)
os.environ["TESTING"] = "1"
os.environ["STORAGE_LOCAL_DIR"] = f"/tmp/softforge_pytest_uploads_{os.getenv('PYTEST_XDIST_WORKER', 'master')}"

import src.core.database as core_db
from src.core.database import Base, discover_and_import_models, get_db
from src.core.text import strip_accents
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

_IS_SQLITE_TEST_DB = TEST_DATABASE_URL.startswith("sqlite")
_KNOWN_TABLE_NAMES = frozenset(Base.metadata.tables.keys())
_touched_sqlite_tables: set[str] = set()
_sqlite_truncate_all_needed = False
_SQLITE_WRITE_TABLE_RE = re.compile(
    r"^\s*(?:INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?)\s+([`\"\[]?[A-Za-z_][A-Za-z0-9_]*[`\"\]]?)",
    re.IGNORECASE,
)

if _IS_SQLITE_TEST_DB:

    @event.listens_for(test_engine.sync_engine, "connect")
    def _configure_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
        dbapi_conn.create_function(
            "unaccent",
            1,
            lambda v: strip_accents(str(v)) if v is not None else None,
        )
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("PRAGMA synchronous = OFF")
            cursor.execute("PRAGMA journal_mode = MEMORY")
        finally:
            cursor.close()

    @event.listens_for(test_engine.sync_engine, "before_cursor_execute")
    def _track_sqlite_writes(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        global _sqlite_truncate_all_needed
        stripped = statement.lstrip()
        head = stripped[:16].upper()
        if not (head.startswith("INSERT") or head.startswith("UPDATE") or head.startswith("REPLACE")):
            return
        match = _SQLITE_WRITE_TABLE_RE.match(stripped)
        if not match:
            _sqlite_truncate_all_needed = True
            return
        table_name = match.group(1).strip('`"[]')
        if table_name in _KNOWN_TABLE_NAMES:
            _touched_sqlite_tables.add(table_name)
        else:
            _sqlite_truncate_all_needed = True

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


@pytest_asyncio.fixture(autouse=True)
async def _reset_rate_limiter() -> AsyncGenerator[None, Any]:
    """Isola o rate limiter em memória por teste.

    O MemoryRateLimiter é singleton global; sem reset, o limite de 60 req/60s do IP
    127.0.0.1 é consumido acumulativamente por toda a suíte (429 espúrios).
    """
    from src.core.ratelimit.limiter import get_rate_limiter

    get_rate_limiter().clear()
    yield
    get_rate_limiter().clear()


def _describe_test_database(url: str) -> str:
    if url.startswith("sqlite"):
        return "sqlite (fallback)"
    db_name = urlsplit(url).path.lstrip("/") or "postgres"
    return f"postgres:{db_name}"


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_database() -> AsyncGenerator[None, Any]:
    """Cria o schema completo do banco de teste antes dos testes e limpa após a execução."""
    print(f"\n[tests] banco: {_describe_test_database(TEST_DATABASE_URL)}", flush=True)
    if not TEST_DATABASE_URL.startswith("sqlite"):
        db_name = urlsplit(TEST_DATABASE_URL).path.lstrip("/") or "postgres"
        try:
            async with test_engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))
        except Exception as exc:
            raise RuntimeError(
                f"Extensão pgvector indisponível no banco de teste '{db_name}': {exc}"
            ) from exc

        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    else:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _touched_sqlite_tables.clear()
        _sqlite_truncate_all_needed = False

    yield

    try:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    except Exception as exc:
        print(f"[tests] Aviso: falha ao limpar schema no teardown ({exc})", flush=True)
    finally:
        await test_engine.dispose()


async def _truncate_all_tables() -> None:
    """Limpa tabelas tocadas entre testes preservando isolamento em Postgres e SQLite."""
    global _sqlite_truncate_all_needed
    tables = list(reversed(Base.metadata.sorted_tables))
    if not tables:
        return
    if _IS_SQLITE_TEST_DB:
        if not _sqlite_truncate_all_needed and not _touched_sqlite_tables:
            return
        target_tables = (
            tables
            if _sqlite_truncate_all_needed
            else [t for t in tables if t.name in _touched_sqlite_tables]
        )
        _touched_sqlite_tables.clear()
        _sqlite_truncate_all_needed = False
        if not target_tables:
            return
        async with test_engine.begin() as conn:
            for table in target_tables:
                await conn.execute(table.delete())
        return

    async with test_engine.begin() as conn:
        table_names = ", ".join(f'"{t.name}"' for t in tables)
        await conn.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, Any]:
    """Fornece uma sessão isolada para cada teste e limpa o banco ao final."""
    async with TestingSessionLocal() as session:
        yield session
        await session.rollback()
    await _truncate_all_tables()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, Any]:
    """Cliente HTTP assíncrono com semântica de transação fiel ao get_db() de produção."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, Any]:
        # Se o teste preparou dados diretamente em db_session sem commitar,
        # confirma antes para que a sessão HTTP isolada enxergue os registros.
        if db_session.in_transaction():
            await db_session.commit()
        async with TestingSessionLocal() as session:
            try:
                yield session
                await session.commit()
                try:
                    from src.slices.conversa.events_bus import flush_queued_conversa_events

                    await flush_queued_conversa_events(session)
                except ImportError:
                    pass
            except Exception:
                await session.rollback()
                raise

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
