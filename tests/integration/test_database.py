import asyncio
from collections.abc import AsyncIterator
from http import HTTPStatus
from io import StringIO

import psycopg
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import event, text
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import AsyncEngine

from litewallet.api.middleware import RequestMiddleware
from litewallet.core.config import Settings
from litewallet.db import health
from litewallet.db.engine import create_engine
from litewallet.db.session import create_session_factory
from tests.integration.postgres import API, Database

pytestmark = pytest.mark.integration
LOCK_KEY = 8361
POOL_SIZE = 2
MIN_CHECKOUT_WAIT = 0.9
MAX_CHECKOUT_WAIT = 3
MIN_PROBE_WAIT = 2.8
MAX_PROBE_WAIT = 4.5
CONCURRENT_REQUESTS = 3


@pytest_asyncio.fixture
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(settings)
    try:
        yield engine
    finally:
        await engine.dispose()


async def wait_for_lock(connection: psycopg.Connection, pid: int) -> None:
    async with asyncio.timeout(3):
        while not connection.execute(
            'SELECT EXISTS (SELECT FROM pg_locks WHERE pid = %s '
            "AND locktype = 'advisory' AND NOT granted)",
            (pid,),
        ).fetchone()[0]:
            await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_sessions_commit_rollback_and_see_only_committed_data(
    database: Database, engine: AsyncEngine
) -> None:
    with database.migrator() as connection:
        with connection.transaction():
            connection.execute(
                'CREATE TABLE litewallet.fixture_entry (value int)'
            )
            connection.execute(
                'GRANT SELECT, INSERT ON litewallet.fixture_entry '
                'TO litewallet_api'
            )

    factory = create_session_factory(engine)
    async with factory() as writer, factory() as reader:
        assert writer is not reader
        assert not writer.sync_session.autobegin
        assert writer.autoflush
        assert not writer.sync_session.expire_on_commit
        with pytest.raises(InvalidRequestError, match='Autobegin is disabled'):
            await writer.execute(text('SELECT 1'))

        async with writer.begin():
            identity = await writer.execute(
                text('SELECT current_database(), current_user, 1')
            )
            assert identity.one() == (database.name, API, 1)
            await writer.execute(
                text('INSERT INTO litewallet.fixture_entry VALUES (42)')
            )
            async with reader.begin():
                writer_pid = await writer.scalar(
                    text('SELECT pg_backend_pid()')
                )
                reader_pid = await reader.scalar(
                    text('SELECT pg_backend_pid()')
                )
                assert writer_pid != reader_pid
                assert (
                    await reader.scalar(
                        text('SELECT count(*) FROM litewallet.fixture_entry')
                    )
                    == 0
                )

        async with writer.begin() as transaction:
            await writer.execute(
                text('INSERT INTO litewallet.fixture_entry VALUES (99)')
            )
            await transaction.rollback()

        async with reader.begin():
            result = await reader.scalars(
                text('SELECT value FROM litewallet.fixture_entry')
            )
            assert result.all() == [42]
    assert engine.pool.checkedout() == 0


@pytest.mark.asyncio
async def test_saturated_pool_rejects_third_checkout_and_readiness(
    client: AsyncClient, app: RequestMiddleware, log_output: StringIO
) -> None:
    engine = app.app.state.engine
    pool = engine.pool
    assert pool.size() == POOL_SIZE
    loop = asyncio.get_running_loop()

    async with engine.connect() as first, engine.connect() as second:
        assert pool.checkedout() == POOL_SIZE
        assert (
            await first.scalar(text('SELECT 1'))
            == await second.scalar(text('SELECT 1'))
            == 1
        )
        start = loop.time()
        with pytest.raises(PoolTimeout):
            async with engine.connect():
                pytest.fail('A terceira conexão entrou no pool saturado.')
        assert MIN_CHECKOUT_WAIT <= loop.time() - start < MAX_CHECKOUT_WAIT

        response = await client.get('/health/ready')
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json() == {'status': 'not_ready'}
        assert pool.checkedout() == POOL_SIZE
        assert 'error_code=timeout' in log_output.getvalue()

    assert pool.checkedout() == 0
    assert (await client.get('/health/ready')).status_code == HTTPStatus.OK
    assert pool.checkedout() == 0


@pytest.mark.asyncio
async def test_query_cancellation_returns_the_connection_to_the_pool(
    database: Database, engine: AsyncEngine
) -> None:
    pid = asyncio.get_running_loop().create_future()

    async def blocked_query() -> None:
        async with engine.begin() as connection:
            pid.set_result(
                await connection.scalar(text('SELECT pg_backend_pid()'))
            )
            await connection.execute(
                text('SELECT pg_advisory_xact_lock(:key)'), {'key': LOCK_KEY}
            )

    with database.admin() as lock:
        lock.execute('SELECT pg_advisory_lock(%s)', (LOCK_KEY,))
        async with asyncio.timeout(8), asyncio.TaskGroup() as tasks:
            task = tasks.create_task(blocked_query())
            await wait_for_lock(lock, await pid)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert engine.pool.checkedout() == 0
        async with engine.connect() as connection:
            assert await connection.scalar(text('SELECT 1')) == 1
    assert engine.pool.checkedout() == 0


@pytest.mark.asyncio
async def test_simultaneous_requests_share_one_real_probe_after_caller_cancels(
    app: RequestMiddleware,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = app.app.state
    checks = 0
    statements = []
    all_checking = asyncio.Event()
    release_query = asyncio.Event()
    original_query = health._query
    original_check = state.readiness_probe.check

    async def check() -> tuple[health.ProbeResult, bool]:
        nonlocal checks
        checks += 1
        if checks == CONCURRENT_REQUESTS:
            all_checking.set()
        return await original_check()

    async def controlled_query(engine: AsyncEngine) -> health.ProbeResult:
        await release_query.wait()
        return await original_query(engine)

    def record(statement: str, **kwargs) -> None:
        statements.append(statement)

    monkeypatch.setattr(state.readiness_probe, 'check', check)
    monkeypatch.setattr(health, '_query', controlled_query)
    event.listen(
        state.engine.sync_engine, 'before_cursor_execute', record, named=True
    )
    try:
        async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
            first = tasks.create_task(client.get('/health/ready'))
            second = tasks.create_task(client.get('/health/ready'))
            third = tasks.create_task(client.get('/health/ready'))
            await all_checking.wait()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            release_query.set()
    finally:
        event.remove(state.engine.sync_engine, 'before_cursor_execute', record)

    assert second.result().status_code == HTTPStatus.OK
    assert third.result().status_code == HTTPStatus.OK
    assert statements == ['SELECT 1']
    assert state.engine.pool.checkedout() == 0


@pytest.mark.asyncio
async def test_readiness_global_deadline_cancels_stalled_database_work(
    app: RequestMiddleware,
    client: AsyncClient,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    log_output: StringIO,
) -> None:
    state = app.app.state
    loop = asyncio.get_running_loop()
    pid = loop.create_future()
    original_query = health._query

    async def stalled_query(engine: AsyncEngine) -> health.ProbeResult:
        async with engine.begin() as connection:
            pid.set_result(
                await connection.scalar(text('SELECT pg_backend_pid()'))
            )
            await connection.execute(
                text('SELECT pg_advisory_xact_lock(:key)'), {'key': LOCK_KEY}
            )
        return await original_query(engine)

    monkeypatch.setattr(health, '_query', stalled_query)
    with database.admin() as lock:
        lock.execute('SELECT pg_advisory_lock(%s)', (LOCK_KEY,))
        async with asyncio.timeout(8), asyncio.TaskGroup() as tasks:
            start = loop.time()
            request = tasks.create_task(client.get('/health/ready'))
            await wait_for_lock(lock, await pid)
            response = await request
            assert MIN_PROBE_WAIT <= loop.time() - start < MAX_PROBE_WAIT
            await state.readiness_probe.close()
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json() == {'status': 'not_ready'}
        assert state.engine.pool.checkedout() == 0

    monkeypatch.setattr(health, '_query', original_query)
    assert (await client.get('/health/ready')).status_code == HTTPStatus.OK
    assert 'error_code=timeout' in log_output.getvalue()


@pytest.mark.asyncio
async def test_readiness_recovers_without_restarting_and_logs_only_transitions(
    database: Database,
    client: AsyncClient,
    app: RequestMiddleware,
    log_output: StringIO,
) -> None:
    engine = app.app.state.engine
    assert (await client.get('/health/ready')).status_code == HTTPStatus.OK
    try:
        database.set_api_access(allowed=False)
        for _ in range(2):
            ready = await client.get('/health/ready')
            live = await client.get('/health/live')
            assert ready.status_code == HTTPStatus.SERVICE_UNAVAILABLE
            assert ready.json() == {'status': 'not_ready'}
            assert live.status_code == HTTPStatus.OK
            assert live.json() == {'status': 'alive'}
            assert (
                ready.headers['Cache-Control']
                == live.headers['Cache-Control']
                == 'no-store'
            )
    finally:
        database.set_api_access(allowed=True)

    for _ in range(2):
        ready = await client.get('/health/ready')
        assert ready.status_code == HTTPStatus.OK
        assert ready.json() == {'status': 'ready'}
    assert app.app.state.engine is engine
    assert engine.pool.checkedout() == 0
    output = log_output.getvalue()
    assert output.count('application.started') == 1
    assert output.count('database.unavailable') == 1
    assert output.count('database.recovered') == 1
    assert 'error_code=unavailable' in output
    assert 'http.request.' not in output
    if database.server.api_password in output:
        pytest.fail('A saída da API contém valor sensível.', pytrace=False)
