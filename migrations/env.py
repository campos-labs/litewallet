"""Configure Alembic for asynchronous PostgreSQL migrations."""

import asyncio
import logging
import sys
from importlib import import_module
from typing import TYPE_CHECKING

from alembic import context
from alembic.util import CommandError
from loguru import logger
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from litewallet.core.config import ConfigurationError, get_migration_settings
from litewallet.core.logging import configure_logging
from litewallet.db.base import SCHEMA, Base
from litewallet.db.engine import postgresql_connection_settings

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection
    from sqlalchemy.schema import SchemaItem

    from litewallet.core.config import MigrationSettings

# Add each domain module that declares models when it is introduced.
MODEL_MODULES: tuple[str, ...] = ()
target_metadata = Base.metadata


def include_name(
    name: str | None, type_: str, _parent_names: dict[str, str | None]
) -> bool:
    return type_ != 'schema' or name == SCHEMA


def include_object(
    obj: SchemaItem,
    _name: str | None,
    type_: str,
    _reflected: bool,
    _compare_to: SchemaItem | None,
) -> bool:
    return type_ != 'table' or obj.schema == SCHEMA


def run_migrations_offline() -> None:
    context.configure(
        dialect_name='postgresql',
        target_metadata=target_metadata,
        version_table_schema=SCHEMA,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=SCHEMA,
        include_schemas=True,
        include_name=include_name,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(settings: MigrationSettings) -> None:
    url, connect_args = postgresql_connection_settings(
        settings, application_name='litewallet-migrator'
    )
    # Reflect the application schema as a named schema.
    connect_args['options'] = '-csearch_path=pg_catalog'
    engine = create_async_engine(
        url,
        connect_args=connect_args,
        poolclass=NullPool,
        echo=False,
        echo_pool=False,
        hide_parameters=True,
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    for name in ('sqlalchemy.engine', 'sqlalchemy.pool', 'psycopg'):
        database_logger = logging.getLogger(name)
        database_logger.handlers = [logging.NullHandler()]
        database_logger.propagate = False

    try:
        settings = get_migration_settings()
    except ConfigurationError as error:
        raise CommandError(str(error)) from None

    configure_logging(settings, stream=sys.stderr)
    logger.bind(event='migration.started').info('Alembic operation started')
    try:
        asyncio.run(run_async_migrations(settings))
    except Exception:
        logger.bind(event='migration.failed').error('Alembic operation failed')
        raise CommandError(
            'Alembic operation failed. Verify the database and revision.'
        ) from None
    logger.bind(event='migration.completed').info(
        'Alembic operation completed'
    )


def run_migrations() -> None:
    for module in MODEL_MODULES:
        import_module(module)
    if context.is_offline_mode():
        run_migrations_offline()
    else:
        run_migrations_online()


if hasattr(context, 'config'):
    run_migrations()
