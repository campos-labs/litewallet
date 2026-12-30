import secrets
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
import pytest
from psycopg import sql

from litewallet.core.config import Settings
from tests.integration.postgres import (
    Database,
    Postgres,
    clear_libpq_environment,
    compose_postgres,
    provision_schema,
)


@pytest.fixture(scope='session')
def postgres() -> Iterator[Postgres]:
    with TemporaryDirectory(prefix='litewallet-postgres-') as directory:
        with compose_postgres(Path(directory)) as server:
            yield server


@pytest.fixture
def database(
    postgres: Postgres,
    monkeypatch: pytest.MonkeyPatch,
    isolated_environment: None,
) -> Iterator[Database]:
    clear_libpq_environment(monkeypatch)
    database = Database(postgres, f'litewallet_test_{secrets.token_hex(8)}')
    name = sql.Identifier(database.name)
    try:
        try:
            with postgres.admin() as connection:
                connection.execute(
                    sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(
                        name
                    )
                )
            provision_schema(database)
        except psycopg.Error as error:
            pytest.fail(
                'PostgreSQL de teste: falha ao preparar base ou schema '
                f'({type(error).__name__}).',
                pytrace=False,
            )
        yield database
    finally:
        # Without FORCE, a leaked session is visible as a teardown failure.
        try:
            with postgres.admin() as connection:
                connection.execute(
                    sql.SQL('DROP DATABASE IF EXISTS {}').format(name)
                )
        except psycopg.Error as error:
            pytest.fail(
                'PostgreSQL de teste: falha ao remover a base isolada '
                f'({type(error).__name__}).',
                pytrace=False,
            )


@pytest.fixture
def settings(database: Database) -> Settings:
    return Settings(**database.environment())
