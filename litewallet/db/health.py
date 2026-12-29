"""Bounded, shared PostgreSQL readiness checks for one application instance."""

import asyncio
from enum import Enum, auto

import psycopg
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine

_PROBE_TIMEOUT = 3.0
_SERVER_UNAVAILABLE = frozenset({'53300', '57P01', '57P02', '57P03'})
_CONNECT_REJECTED = frozenset({'28000', '28P01', '3D000', '42501'})


class ProbeResult(Enum):
    AVAILABLE = auto()
    UNAVAILABLE = auto()
    TIMEOUT = auto()


async def _query(engine: AsyncEngine) -> ProbeResult:
    connecting = True
    try:
        async with engine.connect() as connection:
            connecting = False
            await connection.execute(text('SELECT 1'))
    except PoolTimeoutError:
        if not connecting:
            raise
        return ProbeResult.TIMEOUT
    except DBAPIError as error:
        cause = error.orig
        if connecting and isinstance(cause, psycopg.errors.ConnectionTimeout):
            return ProbeResult.TIMEOUT
        sqlstate = cause.sqlstate if isinstance(cause, psycopg.Error) else None
        if (
            error.connection_invalidated
            or sqlstate in _SERVER_UNAVAILABLE
            or (sqlstate is not None and sqlstate.startswith('08'))
        ):
            return ProbeResult.UNAVAILABLE
        if connecting and (
            sqlstate in _CONNECT_REJECTED
            or (
                sqlstate is None
                and isinstance(cause, psycopg.OperationalError)
            )
        ):
            return ProbeResult.UNAVAILABLE
        raise
    return ProbeResult.AVAILABLE


def _retrieve_exception(task: asyncio.Task[ProbeResult]) -> None:
    # A disconnected caller may leave nobody waiting for this result.
    if not task.cancelled():
        task.exception()


class ReadinessProbe:
    """Share in-flight work without sharing cancellation or caching results."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._task: asyncio.Task[ProbeResult] | None = None
        self._deadline = 0.0
        self._available: bool | None = None

    async def _run(self, deadline: float) -> ProbeResult:
        timeout = asyncio.timeout_at(deadline)
        try:
            async with timeout:
                result = await _query(self._engine)
        except TimeoutError:
            if not timeout.expired():
                raise
            return ProbeResult.TIMEOUT
        if asyncio.get_running_loop().time() >= deadline:
            return ProbeResult.TIMEOUT
        return result

    async def check(self) -> tuple[ProbeResult, bool]:
        """Return the outcome and whether to report an availability change."""
        loop = asyncio.get_running_loop()
        task = self._task
        if task is None or task.done():
            self._deadline = loop.time() + _PROBE_TIMEOUT
            task = self._task = loop.create_task(self._run(self._deadline))
            task.add_done_callback(_retrieve_exception)

        remaining = self._deadline - loop.time()
        if remaining > 0:
            # Unlike directly awaiting the task, wait leaves it running if
            # a caller is cancelled or the driver's cleanup needs more time.
            await asyncio.wait({task}, timeout=remaining)
        result = task.result() if task.done() else ProbeResult.TIMEOUT
        available = result is ProbeResult.AVAILABLE
        changed = False
        if task is self._task and self._available is not available:
            changed = self._available is not None or not available
            self._available = available
        return result, changed

    async def close(self) -> None:
        task = self._task
        if task is None or task.done():
            return
        # Let the deadline cancel the task if it has already expired.
        if asyncio.get_running_loop().time() < self._deadline:
            task.cancel()
        cancelled = None
        while not task.done():
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError as error:
                # The engine must outlive the probe's connection cleanup.
                cancelled = error
        if cancelled is not None:
            raise cancelled
