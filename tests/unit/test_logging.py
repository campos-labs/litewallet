import json
import logging
from io import StringIO
from pathlib import Path

import pytest
from loguru import logger

from litewallet.api.server_logging import ServerHandler
from litewallet.core.config import Settings
from litewallet.core.logging import configure_logging
from tests.support import PRIVATE_MARKER, PROJECT, run_python


@pytest.mark.parametrize('environment', ['development', 'test', 'production'])
def test_operational_logs_only_render_catalog_events_and_allowed_fields(
    environment: str,
    api_values: dict[str, str],
    tmp_path: Path,
    isolated_loguru: None,
) -> None:
    ca = tmp_path / 'ca.pem'
    ca.touch()
    settings = Settings(
        **(api_values | {'APP_ENV': environment}), DATABASE_SSLROOTCERT=ca
    )
    stream = StringIO()
    root_handlers = logging.getLogger().handlers.copy()
    configure_logging(settings, stream=stream)
    configure_logging(settings, stream=stream)

    try:
        raise ValueError(PRIVATE_MARKER)
    except ValueError:
        logger.bind(
            event='http.request.failed',
            request_id='request-42',
            method='GET',
            route='/api/v1/items/{id}',
            status_code=500,
            duration_ms=3.5,
            error_code='internal_error',
            parameters={'password': PRIVATE_MARKER},
        ).exception(PRIVATE_MARKER)
    logger.bind(
        event=PRIVATE_MARKER,
        request_id=PRIVATE_MARKER + ' /',
        route='/api/v1/?token=' + PRIVATE_MARKER,
        status_code=999,
        method=PRIVATE_MARKER,
        duration_ms=float('nan'),
        error_code=PRIVATE_MARKER,
    ).info(PRIVATE_MARKER)

    output = stream.getvalue()
    assert PRIVATE_MARKER not in output
    assert 'ValueError' not in output
    assert 'parameters' not in output
    assert logging.getLogger().handlers == root_handlers
    first, fallback = output.splitlines()
    if environment == 'production':
        record = json.loads(first)
        assert record == {
            'timestamp': record['timestamp'],
            'level': 'ERROR',
            'service': 'LiteWallet',
            'environment': 'production',
            'module': __name__,
            'event': 'http.request.failed',
            'duration_ms': 3.5,
            'error_code': 'internal_error',
            'request_id': 'request-42',
            'method': 'GET',
            'route': '/api/v1/items/{id}',
            'status_code': 500,
        }
        fallback_record = json.loads(fallback)
        assert fallback_record['event'] == 'application.log'
        assert 'request_id' not in fallback_record
        assert 'status_code' not in fallback_record
    else:
        assert 'http.request.failed | HTTP request failed' in first
        assert 'status_code=500' in first
        assert 'request_id=request-42' in first
        assert fallback.endswith('application.log | Application event')
        assert '\x1b' not in output


def test_uvicorn_configuration_sanitizes_native_logs_and_keeps_root(
    tmp_path: Path,
) -> None:
    script = """
import json
import logging
import logging.config
import sys

from litewallet.main import create_server_app
from tests.support import PRIVATE_MARKER

root = logging.getLogger()
root_handler = logging.StreamHandler(sys.stdout)
root.addHandler(root_handler)
with open(sys.argv[1], encoding='utf-8') as file:
    logging.config.dictConfig(json.load(file))

def run_asgi():
    try:
        raise ValueError(PRIVATE_MARKER)
    except ValueError:
        log = logging.getLogger('uvicorn.error')
        log.exception('unexpected %s', PRIVATE_MARKER)
        for namespace in ('sqlalchemy.engine', 'sqlalchemy.pool', 'psycopg'):
            log = logging.getLogger(namespace + '.probe')
            log.exception('driver %s', PRIVATE_MARKER)

run_asgi()
logging.getLogger('uvicorn.access').error('access %s', PRIVATE_MARKER)
assert root.handlers == [root_handler]
root.warning('root-still-active')
try:
    create_server_app()
except SystemExit as error:
    assert error.code == 1
else:
    raise AssertionError('factory should fail without APP_ENV')
"""
    result = run_python(
        tmp_path, '-c', script, str(PROJECT / 'uvicorn-log.json')
    )
    assert PRIVATE_MARKER not in result.stdout + result.stderr
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'root-still-active'
    events = [json.loads(line)['event'] for line in result.stderr.splitlines()]
    assert events == ['server.asgi_failure', 'server.factory_failed']


def test_server_handler_uses_sanitized_fallback_on_write_error(capfd) -> None:
    stream = StringIO()
    stream.close()
    handler = ServerHandler(stream)
    record = logging.LogRecord(
        'uvicorn.error',
        logging.ERROR,
        __file__,
        1,
        '%s',
        (PRIVATE_MARKER,),
        None,
    )

    handler.emit(record)

    assert (
        capfd.readouterr().err
        == 'LiteWallet could not write a Uvicorn log event.\n'
    )
