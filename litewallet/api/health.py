"""Process liveness and application readiness endpoints."""

from contextlib import suppress
from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel

from litewallet.api.errors import REQUEST_ID_HEADER
from litewallet.db.health import ProbeResult, ReadinessProbe

router = APIRouter(prefix='/health', tags=['Health'])

_HEADERS = {
    'Cache-Control': {
        'description': 'Health responses must not be cached.',
        'schema': {'type': 'string'},
    },
    'X-Request-ID': REQUEST_ID_HEADER,
}


class LiveStatus(BaseModel):
    status: Literal['alive'] = 'alive'


class ReadyStatus(BaseModel):
    status: Literal['ready'] = 'ready'


class NotReadyStatus(BaseModel):
    status: Literal['not_ready'] = 'not_ready'


@router.get(
    '/live',
    response_model=LiveStatus,
    responses={HTTPStatus.OK: {'headers': _HEADERS}},
)
async def live(response: Response) -> LiveStatus:
    response.headers['Cache-Control'] = 'no-store'
    return LiveStatus()


@router.get(
    '/ready',
    response_model=ReadyStatus,
    responses={
        HTTPStatus.OK: {'headers': _HEADERS},
        HTTPStatus.SERVICE_UNAVAILABLE: {
            'model': NotReadyStatus,
            'headers': _HEADERS,
        },
    },
)
async def ready(
    request: Request, response: Response
) -> ReadyStatus | JSONResponse:
    if request.app.state.ready:
        probe: ReadinessProbe = request.app.state.readiness_probe
        result, changed = await probe.check()
        if changed:
            # Logging must not override the result of the health check.
            with suppress(Exception):
                _log_transition(result)
        if result is ProbeResult.AVAILABLE and request.app.state.ready:
            response.headers['Cache-Control'] = 'no-store'
            return ReadyStatus()

    request.state.readiness_unavailable = True
    return JSONResponse(
        status_code=HTTPStatus.SERVICE_UNAVAILABLE,
        content=NotReadyStatus().model_dump(),
        headers={'Cache-Control': 'no-store'},
    )


def _log_transition(result: ProbeResult) -> None:
    if result is ProbeResult.AVAILABLE:
        logger.bind(event='database.recovered').info('Database recovered')
    else:
        error_code = (
            'timeout' if result is ProbeResult.TIMEOUT else 'unavailable'
        )
        logger.bind(
            event='database.unavailable', error_code=error_code
        ).warning('Database unavailable')
