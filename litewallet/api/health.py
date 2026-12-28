"""Process liveness and application readiness endpoints."""

from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from litewallet.api.errors import REQUEST_ID_HEADER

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
    if not request.app.state.ready:
        return JSONResponse(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            content=NotReadyStatus().model_dump(),
            headers={'Cache-Control': 'no-store'},
        )
    response.headers['Cache-Control'] = 'no-store'
    return ReadyStatus()
