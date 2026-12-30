"""Application composition and Uvicorn factory."""

import logging
import tomllib
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from loguru import logger

from litewallet.api.errors import install_error_handlers
from litewallet.api.middleware import RequestMiddleware
from litewallet.api.router import create_router
from litewallet.core.config import AppEnvironment, Settings, get_settings
from litewallet.core.logging import configure_logging
from litewallet.db.engine import create_engine
from litewallet.db.health import ReadinessProbe
from litewallet.db.session import create_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    state = app.state
    state.ready = False
    engine = None
    try:
        configure_logging(state.settings)
        engine = create_engine(state.settings)
        factory = create_session_factory(engine)
        probe = ReadinessProbe(engine)
        logger.bind(event='application.started').info('Application started')
    except BaseException:
        with suppress(Exception):
            logger.bind(event='application.startup_failed').error(
                'Application startup failed'
            )
        if engine is not None:
            await engine.dispose()
        raise

    state.engine = engine
    state.session_factory = factory
    state.readiness_probe = probe
    state.ready = True
    try:
        yield
    finally:
        state.ready = False
        try:
            async with AsyncExitStack() as cleanup:
                cleanup.push_async_callback(engine.dispose)
                await probe.close()
            logger.bind(event='application.stopped').info(
                'Application stopped'
            )
        except Exception:
            with suppress(Exception):
                logger.bind(event='application.shutdown_failed').error(
                    'Application shutdown failed'
                )
            raise
        finally:
            state.engine = None
            state.session_factory = None
            state.readiness_probe = None


def create_app(settings: Settings | None = None) -> RequestMiddleware:
    settings = get_settings() if settings is None else settings
    project_file = Path(__file__).resolve().parent.parent / 'pyproject.toml'
    with project_file.open('rb') as file:
        version = tomllib.load(file)['project']['version']

    development = settings.app_env == AppEnvironment.DEVELOPMENT
    production = settings.app_env == AppEnvironment.PRODUCTION
    app = FastAPI(
        title=settings.app_name,
        description='LiteWallet personal finance API.',
        version=version,
        debug=False,
        docs_url='/docs' if development else None,
        redoc_url='/redoc' if development else None,
        openapi_url=None if production else '/openapi.json',
        openapi_tags=[
            {'name': 'Health', 'description': 'Application health.'}
        ],
        lifespan=lifespan,
        telemetry={
            'tracing': False,
            'metrics': False,
            'logs': False,
            'operation_spans': False,
            'auto_configure': False,
        },
    )
    app.state.settings = settings
    app.state.ready = False
    app.include_router(create_router())
    install_error_handlers(app)
    return RequestMiddleware(app)


def create_server_app() -> RequestMiddleware:
    try:
        return create_app()
    except Exception:
        with suppress(Exception):
            logging.getLogger('uvicorn.error').error(
                'LiteWallet application initialization failed.'
            )
        raise SystemExit(1) from None
