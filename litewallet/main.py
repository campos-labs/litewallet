import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from traceback import format_tb
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response, status
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from litewallet.core.config import Settings, get_settings
from litewallet.database.session import (
    check_database,
    create_engine,
    create_session_factory,
)
from litewallet.dependencies import get_session

logger = logging.getLogger('uvicorn.error.litewallet')


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.setLevel(settings.log_level)
        engine = create_engine(settings)
        try:
            factory = create_session_factory(engine)
            try:
                async with factory() as session:
                    await check_database(session)
            except OperationalError, PoolTimeoutError, TimeoutError:
                raise RuntimeError(
                    'PostgreSQL indisponível na inicialização.'
                ) from None
            app.state.engine = engine
            app.state.session_factory = factory
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.get('/health')
    async def health(
        session: Annotated[AsyncSession, Depends(get_session)],
        response: Response,
    ) -> dict[str, str]:
        try:
            await check_database(session)
        except (OperationalError, PoolTimeoutError, TimeoutError) as error:
            logger.warning(
                'Verificação do PostgreSQL falhou (%s).',
                type(error).__name__,
            )
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {'status': 'unavailable'}
        except Exception as error:
            logger.error(
                'Erro inesperado na verificação do PostgreSQL (%s).\n%s',
                type(error).__name__,
                ''.join(format_tb(error.__traceback__)),
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail='Erro interno na verificação de disponibilidade.',
            ) from None
        return {'status': 'ok'}

    return app
