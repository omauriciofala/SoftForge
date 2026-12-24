import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, MetaData, Uuid
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.config import settings


def assert_runtime_database(database_url: str, *, testing: bool = False) -> None:
    """Runtime exige Postgres + Alembic; SQLite só é permitido em TESTING."""
    if testing:
        return
    if "sqlite" in (database_url or "").strip().lower():
        raise RuntimeError(
            "DATABASE_URL=sqlite não é suportado em runtime. "
            "Use o sandbox (bash deploy/local/sandbox.sh up) para Postgres 16 + Alembic. "
            "Para testes rápidos, defina TESTING=1."
        )

# Convenção de nomenclatura de constraints padrão para Alembic e PostgreSQL
POSTGRES_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=POSTGRES_NAMING_CONVENTION)

# Engine assíncrono para PostgreSQL (e SQLite durante testes)
_pool_kwargs: dict[str, Any] = (
    {"pool_size": settings.DB_POOL_SIZE, "max_overflow": settings.DB_MAX_OVERFLOW}
    if settings.DATABASE_URL.startswith("postgresql")
    else {}
)
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG and not settings.is_production,
    future=True,
    pool_pre_ping=True,
    **_pool_kwargs,
)

# Fábrica de sessões assíncronas
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """Classe base declarativa do SQLAlchemy 2.0 com campos auditáveis padrão."""

    metadata = metadata

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


def discover_and_import_models() -> None:
    """Escaneia dinamicamente e importa todos os models.py das fatias verticais.

    Permite que o Alembic (env.py) e a suíte de testes (conftest.py) reconheçam
    todas as tabelas do Base.metadata sem necessidade de imports manuais.
    Cobre os slices do framework (`src/slices`) e do produto (`src/app_slices`).
    """
    from src.core.discovery import iter_slice_modules

    for _ in iter_slice_modules("models"):
        pass


async def release_db_connection(session: AsyncSession) -> None:
    """Encerra a transação de leitura e devolve a conexão ao pool antes de I/O lento.

    Use em rotas que transmitem binários ou chamam serviços externos: sem isso a conexão
    fica presa até o fim da resposta e rajadas esgotam o pool (ZQW-9ZT).
    """
    if session.in_transaction():
        await session.commit()


async def get_db() -> AsyncGenerator[AsyncSession, Any]:
    """Dependência FastAPI que injeta uma sessão do banco com rollback automático em erros."""
    async with AsyncSessionLocal() as session:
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
        finally:
            await session.close()
