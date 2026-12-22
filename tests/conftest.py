import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from litewallet.core.config import Settings

TEST_DATABASE = 'litewallet_test'
TEST_PASSWORD = 'synthetic$%@#:/?&password'


@pytest.fixture
def anyio_backend():
    return 'asyncio'


@pytest.fixture
def postgres_settings():
    return Settings(
        _env_file=None,
        app_env='test',
        app_name='LiteWallet Test',
        debug=False,
        log_level='INFO',
        database_echo=False,
        postgres_host='127.0.0.1',
        postgres_port=int(os.environ.get('LITEWALLET_TEST_PORT', '5433')),
        postgres_db=TEST_DATABASE,
        postgres_user=TEST_DATABASE,
        postgres_password=TEST_PASSWORD,
    )


@pytest.fixture
def test_postgres_admin(postgres_settings):
    with psycopg.connect(
        host=postgres_settings.postgres_host,
        port=postgres_settings.postgres_port,
        dbname=TEST_DATABASE,
        user=TEST_DATABASE,
        password=TEST_PASSWORD,
        connect_timeout=3,
        autocommit=True,
    ) as connection:
        marker = connection.execute(
            "SELECT current_setting('litewallet.integration', true)"
        ).fetchone()
        if marker != ('discardable',):
            pytest.fail('O servidor precisa ser o PostgreSQL de testes.')

        yield connection


@pytest.fixture
def empty_database(postgres_settings, test_postgres_admin):
    name = f'litewallet_test_{uuid4().hex}'
    database = sql.Identifier(name)
    test_postgres_admin.execute(sql.SQL('CREATE DATABASE {}').format(database))
    try:
        yield postgres_settings.model_copy(update={'postgres_db': name})
    finally:
        test_postgres_admin.execute(
            sql.SQL('DROP DATABASE {}').format(database)
        )
