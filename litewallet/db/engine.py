"""Build the PostgreSQL engine without opening a connection."""

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from litewallet.core.config import Settings


def postgresql_connection_settings(
    settings: Settings, *, application_name: str
) -> tuple[URL, dict[str, str | int]]:
    url = URL.create(
        'postgresql+psycopg',
        username=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )
    connect_args = {
        'application_name': application_name,
        'connect_timeout': 2,
        'sslmode': settings.database_sslmode,
    }
    if settings.database_sslmode == 'verify-full':
        connect_args.update(
            sslrootcert=str(settings.database_sslrootcert),
            gssencmode='disable',
        )

    return url, connect_args


def create_engine(settings: Settings) -> AsyncEngine:
    url, connect_args = postgresql_connection_settings(
        settings, application_name='litewallet-api'
    )
    return create_async_engine(
        url,
        connect_args=connect_args,
        pool_size=2,
        max_overflow=0,
        pool_timeout=1,
        pool_pre_ping=True,
        pool_recycle=-1,
        pool_use_lifo=False,
        pool_reset_on_return='rollback',
        hide_parameters=True,
        echo=False,
        echo_pool=False,
    )
