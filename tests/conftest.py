from collections.abc import AsyncIterator, Iterator
from io import StringIO

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from loguru import _defaults, logger  # noqa: PLC2701

from litewallet import main
from litewallet.core import logging as operational_logging
from litewallet.core.config import MigrationSettings, Settings, get_settings
from tests.support import API_VALUES


@pytest.fixture
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for model in (Settings, MigrationSettings):
        for field in model.model_fields.values():
            monkeypatch.delenv(str(field.validation_alias), raising=False)
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


@pytest.fixture
def api_values(isolated_environment: None) -> dict[str, str]:
    return API_VALUES.copy()


@pytest.fixture
def settings(api_values: dict[str, str]) -> Settings:
    return Settings(**api_values)


@pytest.fixture
def isolated_loguru(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Keep the original handlers intact, including the default handler.
    with monkeypatch.context() as patch:
        patch.setattr(logger, '_core', type(logger._core)())
        patch.setattr(_defaults, 'LOGURU_AUTOINIT', False)
        patch.setattr(
            operational_logging, '_state', operational_logging._LoggingState()
        )
        try:
            yield
        finally:
            logger.remove()


@pytest.fixture
def log_output(
    monkeypatch: pytest.MonkeyPatch, isolated_loguru: None
) -> StringIO:
    stream = StringIO()

    def configure(settings: Settings) -> None:
        operational_logging.configure_logging(settings, stream=stream)

    monkeypatch.setattr(main, 'configure_logging', configure)
    return stream


@pytest.fixture
def app(settings: Settings, log_output: StringIO) -> main.RequestMiddleware:
    return main.create_app(settings)


@pytest_asyncio.fixture
async def client(app: main.RequestMiddleware) -> AsyncIterator[AsyncClient]:
    async with (
        LifespanManager(app) as manager,
        AsyncClient(
            transport=ASGITransport(
                app=manager.app, raise_app_exceptions=False
            ),
            base_url='http://litewallet.test',
        ) as client,
    ):
        yield client
