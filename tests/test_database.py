from asyncio import gather

import pytest
from sqlalchemy import select, text

from litewallet.core.config import Settings
from litewallet.database.session import create_engine, create_session_factory

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def database_engine(empty_database):
    engine = create_engine(empty_database)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_special_password_connects_from_environment(
    empty_database, monkeypatch
):
    for key, value in empty_database.model_dump().items():
        if key != 'postgres_password':
            monkeypatch.setenv(key.upper(), str(value))
    password = empty_database.postgres_password.get_secret_value()
    monkeypatch.setenv('POSTGRES_PASSWORD', password)

    settings = Settings(_env_file=None)
    engine = create_engine(settings)
    try:
        assert engine.dialect.driver == 'psycopg'
        assert engine.dialect.is_async
        async with create_session_factory(engine)() as session:
            assert await session.scalar(select(1)) == 1
    finally:
        await engine.dispose()


async def test_concurrent_sessions_return_connections(database_engine):
    factory = create_session_factory(database_engine)
    pool = database_engine.pool

    async def backend_pid(session):
        return await session.scalar(text('SELECT pg_backend_pid()'))

    async with factory() as first, factory() as second:
        assert first is not second
        first_pid, second_pid = await gather(
            backend_pid(first), backend_pid(second)
        )
        assert first_pid != second_pid

    assert pool.checkedout() == 0
    await database_engine.dispose()
    assert pool.checkedin() == 0


async def test_explicit_transaction_commits_and_rolls_back(database_engine):
    factory = create_session_factory(database_engine)
    async with factory.begin() as session:
        await session.execute(text('CREATE TABLE sample (value integer)'))
        await session.execute(text('INSERT INTO sample VALUES (1)'))

    async def abort_transaction():
        async with factory.begin() as session:
            await session.execute(text('INSERT INTO sample VALUES (2)'))
            raise RuntimeError('abort transaction')

    with pytest.raises(RuntimeError, match='abort transaction'):
        await abort_transaction()

    async with factory() as session:
        result = await session.scalars(text('SELECT value FROM sample'))
        assert result.all() == [1]
