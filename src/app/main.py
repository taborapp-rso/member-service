"""Member Service application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes
from app.api.errors import install_domain_error_handler
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.features import FeatureFlags
from app.core.health import build_health_router
from app.core.logging import install_request_logging, setup_logging
from app.core.metrics import setup_metrics
from app.infrastructure.db import check_db, get_engine

DESCRIPTION = """
Upravljanje članov Rodu bistre Savinje: profili, potrjevanje registracij in seznam pričakovanih članov.

Vse napake imajo obliko `{"error": {"code": "...", "message": "..."}}`.
Avtentikacija: `Authorization: Bearer <dostopni žeton Keycloak>`.
"""


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level, settings.service_name)
    routes.flags = FeatureFlags(
        settings.features_file, routes.FEATURE_DEFAULTS, settings.features_reload_seconds
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        routes.flags.start()
        yield
        await routes.flags.stop()
        await get_engine().dispose()

    app = FastAPI(
        title="TaborApp Member Service",
        version="1.0.0",
        description=DESCRIPTION,
        docs_url="/api/members/docs",
        redoc_url=None,
        openapi_url="/api/members/openapi.json",
        lifespan=lifespan,
    )
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    install_request_logging(app)
    install_error_handlers(app)
    install_domain_error_handler(app)
    setup_metrics(app)
    app.include_router(build_health_router(check_db, settings.service_name))
    app.include_router(routes.members)
    app.include_router(routes.expected)
    app.include_router(routes.internal)
    return app


app = create_app()
