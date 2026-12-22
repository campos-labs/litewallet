from asyncio import run
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from litewallet.core.config import get_settings
from litewallet.database.base import Base
from litewallet.database.session import CONNECT_TIMEOUT

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

target_metadata = Base.metadata


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={'connect_timeout': CONNECT_TIMEOUT},
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    except DBAPIError as error:
        driver_error = error.orig
        sqlstate = getattr(driver_error, 'sqlstate', None) or 'indisponível'
        detail = f'{type(driver_error).__name__}, SQLSTATE {sqlstate}'
        raise RuntimeError(
            f'Falha do PostgreSQL na migração ({detail}).'
        ) from None
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        dialect_name='postgresql',
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run(run_online())
