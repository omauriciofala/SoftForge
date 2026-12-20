import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.core.database import assert_runtime_database, engine
from src.core.discovery import discover_extra_routers, discover_routers
from src.core.errors import register_exception_handlers
from src.core.i18n import DEFAULT_LOCALE, SUPPORTED_LOCALES, get_translations_catalog, t
from src.core.logging import logger, setup_logging
from src.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from src.core.queue import close_queue_pool, init_queue_pool
from src.core.ratelimit import check_rate_limit, get_client_ip


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, Any]:
    setup_logging()
    assert_runtime_database(
        settings.DATABASE_URL,
        testing=os.getenv("TESTING") == "1",
    )
    logger.info(
        f"Iniciando {settings.PROJECT_NAME} v{settings.VERSION} no ambiente '{settings.ENVIRONMENT}'"
    )
    await init_queue_pool()
    if os.getenv("TESTING") != "1":
        try:
            from src.core.database import AsyncSessionLocal
            from src.slices.conversa.calls_service import reconcile_orphaned_calls

            async with AsyncSessionLocal() as rec_session:
                rec_res = await reconcile_orphaned_calls(rec_session)
                if rec_res.reconciled_ids:
                    logger.info(
                        f"[ConversaCalls] {len(rec_res.reconciled_ids)} chamada(s) órfã(s) reconciliada(s) no boot."
                    )
        except Exception as exc:
            logger.debug(f"[ConversaCalls] Reconciliação de boot ignorada: {exc}")
    yield
    logger.info("Encerrando conexões com fila e banco de dados...")
    await close_queue_pool()
    await engine.dispose()
    logger.info("Servidor finalizado com sucesso.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    description="SoftForge API — Framework Fullstack AI-Native construído sobre Vertical Slice Architecture.",
    lifespan=lifespan,
)

# Registra handlers de erro e middleware de correlação
register_exception_handlers(app)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestContextMiddleware)

# Configuração de CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registro automático dos roteadores das fatias verticais (src/slices + src/app_slices).
# Para adicionar um slice basta criar <pacote>/<slice>/router.py expondo `router`.
for slice_router in discover_routers():
    app.include_router(slice_router, prefix=settings.API_V1_STR)

for extra_prefix, extra_router in discover_extra_routers():
    app.include_router(extra_router, prefix=extra_prefix)


@app.get("/health", tags=["Sistema"])
async def healthcheck() -> dict[str, Any]:
    """Endpoint de checagem de saúde e vitalidade da API."""
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "timestamp": datetime.now(UTC).isoformat(),
    }


@app.get(
    f"{settings.API_V1_STR}/system/rate-limit",
    tags=["Sistema"],
    summary="Consultar cota de rate limit",
    description="Permite que clientes e agentes autônomos de IA consultem sua cota de requisições e IP detectado.",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="system_quota"))],
)
async def get_rate_limit_status(
    request: Request,
    response: Response,
) -> dict[str, Any]:
    client_ip = get_client_ip(request)
    return {
        "status": "active",
        "client_ip": client_ip,
        "limit": int(response.headers.get("X-RateLimit-Limit", "60")),
        "remaining": int(response.headers.get("X-RateLimit-Remaining", "59")),
        "reset_time": int(response.headers.get("X-RateLimit-Reset", "0")),
    }


@app.get(
    f"{settings.API_V1_STR}/system/i18n",
    tags=["Sistema"],
    summary="Consultar status de internacionalização (i18n)",
    description="Informa o idioma detectado da requisição, idiomas suportados pelo framework e mensagens traduzidas.",
)
async def get_i18n_status(request: Request) -> dict[str, Any]:
    locale = getattr(request.state, "locale", DEFAULT_LOCALE)
    return {
        "current_locale": locale,
        "default_locale": DEFAULT_LOCALE,
        "supported_locales": list(SUPPORTED_LOCALES),
        "welcome_message": t("system.welcome", locale=locale),
        "translations_count": len(get_translations_catalog(locale)),
    }


if settings.SERVE_SPA:
    from pathlib import Path

    from src.core.spa import mount_spa

    mount_spa(app, Path(settings.WEB_DIST_DIR))

