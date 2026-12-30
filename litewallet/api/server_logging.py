"""Sanitized output for Uvicorn's process and protocol messages."""

import json
import logging
import os
import sys
from contextlib import suppress
from datetime import UTC, datetime
from typing import TextIO

_LEVELS = {
    logging.DEBUG: 'DEBUG',
    logging.INFO: 'INFO',
    logging.WARNING: 'WARNING',
    logging.ERROR: 'ERROR',
    logging.CRITICAL: 'CRITICAL',
}
_EVENTS = {
    ('basereload', 'run'): 'server.reload',
    ('basereload', 'startup'): 'server.reload',
    ('basereload', 'shutdown'): 'server.reload',
    ('config', 'load'): 'server.configuration',
    ('main', 'create_server_app'): 'server.factory_failed',
    ('on', 'startup'): 'server.startup',
    ('on', 'shutdown'): 'server.shutdown',
    ('server', 'shutdown'): 'server.shutdown',
}
_WRITE_FAILURE = b'LiteWallet could not write a Uvicorn log event.\n'


class ServerFormatter(logging.Formatter):
    """Render a fixed event label and validated logging metadata."""

    @staticmethod
    def format(record: logging.LogRecord) -> str:
        event = _EVENTS.get((record.module, record.funcName))
        if event == 'server.shutdown' and record.msg == (
            'Cancel %s running task(s), timeout graceful shutdown exceeded'
        ):
            event = 'server.drain_timeout'
        elif event is None:
            if record.funcName == 'run_asgi':
                event = 'server.asgi_failure'
            elif record.levelno >= logging.ERROR:
                event = 'server.error'
            else:
                event = 'server.event'
        return json.dumps(
            {
                'timestamp': datetime.fromtimestamp(
                    record.created, UTC
                ).isoformat(timespec='milliseconds'),
                'level': _LEVELS.get(record.levelno, 'UNKNOWN'),
                'service': 'uvicorn',
                'event': event,
            },
            ensure_ascii=True,
        )


class ServerHandler(logging.Handler):
    """Write sanitized records without invoking logging's error reporter."""

    def __init__(self, stream: TextIO | None = None) -> None:
        super().__init__()
        self.stream = sys.stderr if stream is None else stream

    @staticmethod
    def format(record: logging.LogRecord) -> str:
        return ServerFormatter.format(record)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self.stream is None:
                raise OSError('Server logging stream is unavailable')
            self.stream.write(self.format(record) + '\n')
            self.stream.flush()
        except Exception:
            # Bypass the Python stream and logging itself on the error path.
            with suppress(Exception):
                os.write(2, _WRITE_FAILURE)
