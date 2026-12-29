import asyncio
from http import HTTPStatus
from io import StringIO
from pathlib import Path
from uuid import UUID

import pytest
from asgi_lifespan import LifespanManager
from fastapi import APIRouter, HTTPException, Response
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from litewallet import main
from litewallet.api.dependencies import SessionDependency
from litewallet.api.middleware import RequestMiddleware
from litewallet.api.router import create_router
from litewallet.core.config import Settings
from litewallet.db import health
from tests.support import PRIVATE_MARKER

UUID_VERSION = 4


@pytest.fixture
def app(
    settings: Settings, log_output: StringIO, monkeypatch: pytest.MonkeyPatch
) -> RequestMiddleware:
    router = APIRouter(prefix='/fixture')

    @router.get('/items/{identifier}')
    async def item(identifier: int, response: Response) -> dict[str, int]:
        response.headers['X-Request-ID'] = PRIVATE_MARKER
        return {'identifier': identifier}

    @router.get('/error/{status}')
    async def error(status: int) -> None:
        raise HTTPException(
            status_code=status,
            detail=PRIVATE_MARKER,
            headers={
                'WWW-Authenticate': 'Bearer',
                'Allow': 'GET',
                'Location': '/fixture/redirect',
                'Retry-After': '5',
                'X-Private': PRIVATE_MARKER,
            },
        )

    @router.get('/invalid-header')
    async def invalid_header() -> None:
        raise HTTPException(503, headers={'Retry-After': '5\n6'})

    @router.get('/unexpected')
    async def unexpected() -> None:
        raise RuntimeError(PRIVATE_MARKER)

    @router.get('/session')
    async def session_flags(session: SessionDependency) -> dict[str, bool]:
        return {'in_transaction': session.in_transaction()}

    monkeypatch.setattr(main, 'create_router', lambda: create_router(router))
    return main.create_app(settings)


@pytest.mark.asyncio
async def test_factory_instances_own_their_lifespan_resources(
    app: RequestMiddleware,
    settings: Settings,
    log_output: StringIO,
) -> None:
    other = main.create_app(settings)
    state = app.app.state
    assert state is not other.app.state
    assert state.settings is settings
    assert not state.ready
    assert not hasattr(state, 'engine')

    async with LifespanManager(app):
        assert state.ready
        assert state.engine is not None
        assert state.session_factory.kw['bind'] is state.engine
        assert state.readiness_probe is not None
        assert not other.app.state.ready
        engine = state.engine
        initial_pool = engine.pool

    assert engine.pool is not initial_pool
    assert not state.ready
    assert (
        state.engine is state.session_factory is state.readiness_probe is None
    )
    assert log_output.getvalue().count('application.started') == 1
    assert log_output.getvalue().count('application.stopped') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('environment', 'expected'),
    [
        ('development', (200, 200, 200)),
        ('test', (200, 404, 404)),
        ('production', (404, 404, 404)),
    ],
    ids=['development', 'test', 'production'],
)
async def test_docs_follow_environment(
    environment: str,
    expected: tuple[int, int, int],
    api_values: dict[str, str],
    tmp_path: Path,
    log_output: StringIO,
) -> None:
    ca = tmp_path / 'ca.pem'
    ca.touch()
    app = main.create_app(
        Settings(
            **(api_values | {'APP_ENV': environment}), DATABASE_SSLROOTCERT=ca
        )
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url='http://litewallet.test'
    ) as client:
        openapi = await client.get('/openapi.json')
        swagger = await client.get('/docs')
        redoc = await client.get('/redoc')
    assert (
        openapi.status_code,
        swagger.status_code,
        redoc.status_code,
    ) == expected
    if openapi.is_success:
        paths = openapi.json()['paths']
        ready = paths['/health/ready']['get']['responses']
        assert set(ready) == {'200', '503'}
        for response in ready.values():
            assert response['headers']['Cache-Control']
            assert (
                response['headers']['X-Request-ID']['schema']['format']
                == 'uuid'
            )


@pytest.mark.asyncio
async def test_liveness_and_readiness_before_startup(
    app: RequestMiddleware,
) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url='http://litewallet.test'
    ) as client:
        live = await client.get('/health/live')
        ready = await client.get('/health/ready')

    assert live.status_code == HTTPStatus.OK
    assert live.json() == {'status': 'alive'}
    assert ready.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert ready.json() == {'status': 'not_ready'}
    assert (
        live.headers['Cache-Control']
        == ready.headers['Cache-Control']
        == 'no-store'
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('result', 'status', 'body'),
    [
        (health.ProbeResult.AVAILABLE, 200, 'ready'),
        (health.ProbeResult.UNAVAILABLE, 503, 'not_ready'),
        (health.ProbeResult.TIMEOUT, 503, 'not_ready'),
    ],
    ids=['available', 'unavailable', 'timeout'],
)
async def test_readiness_http_contract(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    result: health.ProbeResult,
    status: int,
    body: str,
) -> None:
    async def query(engine: AsyncEngine) -> health.ProbeResult:
        return result

    monkeypatch.setattr(health, '_query', query)
    response = await client.get('/health/ready')
    assert response.status_code == status
    assert response.json() == {'status': body}
    assert response.headers['Cache-Control'] == 'no-store'


@pytest.mark.asyncio
async def test_versioned_router_request_id_and_openapi(
    client: AsyncClient, log_output: StringIO
) -> None:
    response = await client.get(
        '/api/v1/fixture/items/42',
        params={'private': PRIVATE_MARKER},
        headers={'X-Request-ID': PRIVATE_MARKER},
    )
    assert response.status_code == HTTPStatus.OK
    assert response.json() == {'identifier': 42}
    [request_id] = response.headers.get_list('x-request-id')
    assert UUID(request_id).version == UUID_VERSION
    unversioned = await client.get('/fixture/items/42')
    assert unversioned.status_code == HTTPStatus.NOT_FOUND
    assert unversioned.headers['X-Request-ID'] != request_id
    openapi = (await client.get('/openapi.json')).json()
    operation = openapi['paths']['/api/v1/fixture/items/{identifier}']['get']
    validation = operation['responses']['422']
    assert validation['content']['application/json']['schema'] == {
        '$ref': '#/components/schemas/ErrorResponse'
    }
    assert validation['headers']['X-Request-ID']['schema']['format'] == 'uuid'
    output = log_output.getvalue()
    assert f'request_id={request_id}' in output
    assert 'route=/api/v1/fixture/items/{identifier}' in output
    assert '/items/42' not in output
    assert PRIVATE_MARKER not in output


@pytest.mark.asyncio
async def test_request_session_starts_without_implicit_transaction(
    client: AsyncClient,
) -> None:
    response = await client.get('/api/v1/fixture/session')
    assert response.status_code == HTTPStatus.OK
    assert response.json() == {'in_transaction': False}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('method', 'path', 'status', 'expected'),
    [
        ('GET', '/missing', 404, ('not_found', 'Resource not found.')),
        (
            'POST',
            '/health/live',
            405,
            ('method_not_allowed', 'Method not allowed.'),
        ),
        (
            'GET',
            f'/api/v1/fixture/items/{PRIVATE_MARKER}',
            422,
            ('validation_error', 'Request validation failed.'),
        ),
        (
            'GET',
            '/api/v1/fixture/unexpected',
            500,
            ('internal_server_error', 'An unexpected error occurred.'),
        ),
    ],
    ids=['not-found', 'method', 'validation', 'unexpected'],
)
async def test_error_contract(
    client: AsyncClient,
    method: str,
    path: str,
    status: int,
    expected: tuple[str, str],
) -> None:
    response = await client.request(method, path)
    code, detail = expected
    assert response.status_code == status
    assert response.json() == {'code': code, 'detail': detail}
    assert UUID(response.headers['X-Request-ID']).version == UUID_VERSION
    if status == HTTPStatus.METHOD_NOT_ALLOWED:
        assert response.headers['Allow'] == 'GET'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('status', 'public_header', 'value'),
    [
        (204, None, None),
        (307, 'Location', '/fixture/redirect'),
        (401, 'WWW-Authenticate', 'Bearer'),
        (405, 'Allow', 'GET'),
        (429, 'Retry-After', '5'),
        (503, 'Retry-After', '5'),
    ],
)
async def test_only_status_appropriate_public_headers_are_forwarded(
    client: AsyncClient,
    status: int,
    public_header: str | None,
    value: str | None,
) -> None:
    response = await client.get(f'/api/v1/fixture/error/{status}')
    assert response.status_code == status
    assert 'X-Private' not in response.headers
    for header in ('Allow', 'Location', 'Retry-After', 'WWW-Authenticate'):
        assert response.headers.get(header) == (
            value if header == public_header else None
        )
    assert PRIVATE_MARKER not in response.text
    if status == HTTPStatus.NO_CONTENT:
        assert response.content == b''


@pytest.mark.asyncio
async def test_control_characters_in_public_header_are_rejected(
    client: AsyncClient,
) -> None:
    response = await client.get('/api/v1/fixture/invalid-header')
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert 'Retry-After' not in response.headers


@pytest.mark.asyncio
async def test_middleware_propagates_cancellation_and_logs_safely(
    log_output: StringIO, settings: Settings
) -> None:
    entered = asyncio.Event()

    async def blocked(scope, receive, send) -> None:
        entered.set()
        await asyncio.Future()

    app = main.create_app(settings)
    async with (
        LifespanManager(app),
        AsyncClient(
            transport=ASGITransport(app=RequestMiddleware(blocked)),
            base_url='http://litewallet.test',
        ) as client,
        asyncio.timeout(5),
        asyncio.TaskGroup() as tasks,
    ):
        task = tasks.create_task(client.get(f'/{PRIVATE_MARKER}'))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    output = log_output.getvalue()
    assert output.count('http.request.failed') == 1
    assert 'error_code=cancelled' in output
    assert PRIVATE_MARKER not in output
