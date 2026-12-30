"""Explicit configuration of the LiteWallet Loguru sink."""

from __future__ import annotations

import json
import re
import sys
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC
from http import HTTPMethod, HTTPStatus
from threading import Lock
from typing import TYPE_CHECKING

from litewallet.core.config import AppEnvironment

if TYPE_CHECKING:
    from typing import TextIO

    from loguru import Message, Record

    from litewallet.core.config import LogLevel, Settings

_FALLBACK_EVENT = 'application.log'
_EVENT_LABELS = {
    _FALLBACK_EVENT: 'Application event',
    'configuration.loaded': 'Configuration loaded',
    'configuration.invalid': 'Invalid configuration',
    'application.started': 'Application started',
    'application.stopped': 'Application stopped',
    'application.startup_failed': 'Application startup failed',
    'application.shutdown_failed': 'Application shutdown failed',
    'http.request.completed': 'HTTP request completed',
    'http.request.failed': 'HTTP request failed',
    'database.unavailable': 'Database unavailable',
    'database.recovered': 'Database recovered',
    'migration.started': 'Alembic operation started',
    'migration.completed': 'Alembic operation completed',
    'migration.failed': 'Alembic operation failed',
    'workflow.started': 'Workflow started',
    'workflow.completed': 'Workflow completed',
}
_ERROR_CODES = {
    'cancelled',
    'client_disconnected',
    'invalid_configuration',
    'internal_error',
    'timeout',
    'unavailable',
}
_LEVEL_COLORS = {
    'TRACE': '\x1b[36m',
    'DEBUG': '\x1b[36m',
    'INFO': '\x1b[1m',
    'SUCCESS': '\x1b[32m',
    'WARNING': '\x1b[33m',
    'ERROR': '\x1b[31m',
    'CRITICAL': '\x1b[1;31m',
}
_MODULE_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_.]{0,127}')
_CONTEXT_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
_ROUTE_TEMPLATE = re.compile(r'/[A-Za-z0-9_./{}:-]{0,255}')
_HTTP_STATUS_LIMIT = 600
_MAX_JSON_INTEGER = 2**53 - 1
_WRITE_FAILURE = 'LiteWallet could not write an operational log event.\n'


def _event_fields(
    record: Record, service: str, environment: AppEnvironment
) -> dict[str, str | int | float]:
    extra = record['extra']
    event = extra.get('event')
    module = record['name']
    level = record['level'].name
    timestamp = (
        record['time'].astimezone(UTC).isoformat(timespec='milliseconds')
    )
    fields: dict[str, str | int | float] = {
        'timestamp': timestamp,
        'level': level if level in _LEVEL_COLORS else 'UNKNOWN',
        'service': service,
        'environment': environment.value,
        'module': 'unknown',
        'event': _FALLBACK_EVENT,
    }
    if module and _MODULE_NAME.fullmatch(module):
        fields['module'] = module
    if type(event) is str and event in _EVENT_LABELS:
        fields['event'] = event

    duration = extra.get('duration_ms')
    if type(duration) in {int, float} and 0 <= duration <= _MAX_JSON_INTEGER:
        fields['duration_ms'] = duration

    error_code = extra.get('error_code')
    if type(error_code) is str and error_code in _ERROR_CODES:
        fields['error_code'] = error_code

    for name in ('request_id', 'workflow_id'):
        identifier = extra.get(name)
        if type(identifier) is str and _CONTEXT_ID.fullmatch(identifier):
            fields[name] = identifier

    method = extra.get('method')
    if type(method) is str and method in HTTPMethod:
        fields['method'] = method

    route = extra.get('route')
    if type(route) is str and _ROUTE_TEMPLATE.fullmatch(route):
        fields['route'] = route

    status_code = extra.get('status_code')
    if (
        type(status_code) is int
        and HTTPStatus.CONTINUE <= status_code < _HTTP_STATUS_LIMIT
    ):
        fields['status_code'] = status_code

    return fields


def _text_line(fields: dict[str, str | int | float], *, color: bool) -> str:
    event = str(fields['event'])
    level = str(fields['level'])
    if color and level in _LEVEL_COLORS:
        level = f'{_LEVEL_COLORS[level]}{level}\x1b[0m'

    parts = [
        str(fields['timestamp']),
        level,
        str(fields['module']),
        event,
        _EVENT_LABELS[event],
    ]
    for name in (
        'method',
        'route',
        'status_code',
        'duration_ms',
        'error_code',
        'request_id',
        'workflow_id',
    ):
        if name in fields:
            parts.append(f'{name}={fields[name]}')
    return ' | '.join(parts)


def _supports_color(stream: TextIO | None) -> bool:
    if stream is not None:
        with suppress(Exception):
            return stream.isatty()
    return False


def _report_write_failure() -> None:
    if sys.stderr is not None:
        with suppress(Exception):
            sys.stderr.write(_WRITE_FAILURE)
            sys.stderr.flush()


@dataclass(frozen=True)
class _OperationalSink:
    environment: AppEnvironment
    service: str
    level: LogLevel
    color: bool
    stream: TextIO | None = field(compare=False, repr=False)

    def _line(self, message: Message) -> str:
        fields = _event_fields(message.record, self.service, self.environment)
        if self.environment == AppEnvironment.PRODUCTION:
            return json.dumps(fields, ensure_ascii=True, allow_nan=False)
        return _text_line(fields, color=self.color)

    def write(self, message: Message) -> None:
        try:
            if self.stream is None:
                raise OSError('Logging stream is unavailable')
            self.stream.write(self._line(message) + '\n')
            self.stream.flush()
        except Exception:
            _report_write_failure()


@dataclass
class _LoggingState:
    active: tuple[int, _OperationalSink] | None = None
    lock: Lock = field(default_factory=Lock)


_state = _LoggingState()


def configure_logging(
    settings: Settings, *, stream: TextIO | None = None
) -> None:
    """Install the process sink before starting concurrent application work."""
    from loguru import _defaults, logger  # noqa: PLC0415, PLC2701

    if stream is None:
        stream = (
            sys.stdout
            if settings.app_env == AppEnvironment.PRODUCTION
            else sys.stderr
        )

    sink = _OperationalSink(
        environment=settings.app_env,
        service=settings.app_name,
        level=settings.log_level,
        color=(
            settings.app_env == AppEnvironment.DEVELOPMENT
            and _supports_color(stream)
        ),
        stream=stream,
    )
    with _state.lock:
        if _state.active is None:
            # Loguru reserves sink 0 for its built-in sink when auto-init runs.
            # With auto-init disabled, a third party can own that identifier.
            if _defaults.LOGURU_AUTOINIT:
                with suppress(ValueError):
                    logger.remove(0)
        else:
            handler_id, active = _state.active
            if active == sink and active.stream is stream:
                return
            with suppress(ValueError):
                logger.remove(handler_id)

        _state.active = (
            logger.add(
                sink.write,
                level=settings.log_level,
                # The sink renders the allowed fields for both output formats.
                format=lambda _: '',
                serialize=False,
                colorize=False,
                backtrace=False,
                diagnose=False,
                enqueue=False,
                catch=False,
            ),
            sink,
        )
