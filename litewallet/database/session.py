from asyncio import timeout

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from litewallet.core.config import Settings

CONNECT_TIMEOUT = 3
CHECK_TIMEOUT = 5


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        echo=settings.database_echo,
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args={'connect_timeout': CONNECT_TIMEOUT},
    )


def create_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_database(session: AsyncSession) -> None:
    async with timeout(CHECK_TIMEOUT):
        await session.execute(select(1))
