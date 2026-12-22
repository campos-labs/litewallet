from unittest.mock import AsyncMock

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from litewallet.main import create_app

pytestmark = pytest.mark.integration


def test_application_lifespan_disposes_engine(empty_database, monkeypatch):
    dispose = AsyncMock()
    original = AsyncEngine.dispose

    async def record_dispose(engine):
        await original(engine)
        await dispose()

    monkeypatch.setattr(AsyncEngine, 'dispose', record_dispose)
    app = create_app(empty_database)

    with TestClient(app):
        assert app.state.engine.dialect.is_async
        assert app.state.engine.pool.checkedout() == 0

    dispose.assert_awaited_once()


def test_failed_startup_disposes_engine_without_exposing_credentials(
    empty_database, monkeypatch
):
    dispose = AsyncMock()
    original = AsyncEngine.dispose

    async def record_dispose(engine):
        await original(engine)
        await dispose()

    monkeypatch.setattr(AsyncEngine, 'dispose', record_dispose)
    invalid_password = 'synthetic-invalid-password'
    settings = empty_database.model_copy(
        update={'postgres_password': SecretStr(invalid_password)}
    )
    with (
        pytest.raises(RuntimeError, match='PostgreSQL indisponível') as error,
        TestClient(create_app(settings)),
    ):
        pytest.fail('O startup deve rejeitar a senha inválida.')

    assert invalid_password not in str(error.value)
    assert error.value.__suppress_context__
    dispose.assert_awaited_once()


def test_application_starts_and_connects_to_postgresql(empty_database):
    with TestClient(create_app(empty_database)) as client:
        response = client.get('/health')

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {'status': 'ok'}


def test_health_reports_database_unavailable(
    empty_database,
    test_postgres_admin,
):
    database = empty_database.postgres_db
    with TestClient(create_app(empty_database)) as client:
        test_postgres_admin.execute(
            sql.SQL('ALTER DATABASE {} ALLOW_CONNECTIONS false').format(
                sql.Identifier(database)
            )
        )
        try:
            test_postgres_admin.execute(
                'SELECT pg_terminate_backend(pid, 3000) '
                'FROM pg_stat_activity WHERE datname = %s',
                (database,),
            )
            response = client.get('/health')
        finally:
            test_postgres_admin.execute(
                sql.SQL('ALTER DATABASE {} ALLOW_CONNECTIONS true').format(
                    sql.Identifier(database)
                )
            )
        recovery = client.get('/health')

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert response.json() == {'status': 'unavailable'}
    assert recovery.status_code == status.HTTP_200_OK


def test_health_keeps_unexpected_error_details_internal(
    empty_database, monkeypatch, caplog
):
    sensitive_message = 'synthetic-private-detail'

    async def unexpected_failure(session):
        raise ValueError(sensitive_message)

    settings = empty_database.model_copy(update={'debug': True})
    with TestClient(create_app(settings)) as client:
        monkeypatch.setattr(
            'litewallet.main.check_database', unexpected_failure
        )
        response = client.get('/health')

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert sensitive_message not in response.text
    assert sensitive_message not in caplog.text
    assert 'ValueError' in caplog.text
