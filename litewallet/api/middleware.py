"""Request tracing and operational logging at the ASGI boundary."""

from asyncio import CancelledError
from contextlib import suppress
from http import HTTPStatus
from time import monotonic
from uuid import uuid4

from fastapi.routing import APIRouter, iter_route_contexts
from loguru import logger
from starlette.requests import ClientDisconnect
from starlette.routing import BaseRoute
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_HEALTH_ROUTES = frozenset({'/health/live', '/health/ready'})


def _route_template(scope: Scope) -> str | None:
    router = scope.get('router')
    route = scope.get('route')
    if not isinstance(router, APIRouter) or not isinstance(route, BaseRoute):
        return None
    # An original route can be registered under more than one prefix.
    templates = {
        context.path_format
        for context in iter_route_contexts(router.routes)
        if context.original_route is route
    }
    return templates.pop() if len(templates) == 1 else None


def _with_request_id(message: Message, request_id: str) -> Message:
    headers = [
        (name, value)
        for name, value in message.get('headers', [])
        if name.lower() != b'x-request-id'
    ]
    headers.append((b'x-request-id', request_id.encode('ascii')))
    return {**message, 'headers': headers}


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        scope.setdefault('state', {})['request_id'] = request_id
        started = monotonic()
        status_code = None
        completed = False
        disconnected = False
        error_code = None

        async def receive_request() -> Message:
            nonlocal disconnected
            message = await receive()
            if message['type'] == 'http.disconnect' and not completed:
                disconnected = True
            return message

        async def send_response(message: Message) -> None:
            nonlocal status_code, completed, disconnected
            if disconnected:
                return
            message_type = message['type']
            if message_type == 'http.response.start':
                message = _with_request_id(message, request_id)
            try:
                await send(message)
            except OSError:
                disconnected = True
                raise
            if message_type == 'http.response.start':
                status_code = int(message['status'])
            elif message_type == 'http.response.body':
                completed = not message.get('more_body', False)

        with logger.contextualize(request_id=request_id):
            try:
                await self.app(scope, receive_request, send_response)
            except CancelledError:
                error_code = 'cancelled'
                raise
            except ClientDisconnect:
                disconnected = True
                raise
            except TimeoutError:
                error_code = 'timeout'
                raise
            except BaseException:
                error_code = 'internal_error'
                raise
            finally:
                # A logging failure must never replace an ASGI failure.
                with suppress(Exception):
                    _log_request(
                        scope,
                        started,
                        status_code,
                        'client_disconnected' if disconnected else error_code,
                        completed=completed,
                    )


def _log_request(
    scope: Scope,
    started: float,
    status_code: int | None,
    error_code: str | None,
    *,
    completed: bool,
) -> None:
    if (
        error_code is None
        and completed
        and status_code == HTTPStatus.SERVICE_UNAVAILABLE
        and scope.get('state', {}).get('readiness_unavailable') is True
    ):
        return
    if error_code is None:
        if status_code == HTTPStatus.SERVICE_UNAVAILABLE:
            error_code = 'unavailable'
        elif (
            not completed
            or status_code is None
            or status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
        ):
            error_code = 'internal_error'
    duration_ms = round((monotonic() - started) * 1000, 3)
    template = None
    with suppress(Exception):
        template = _route_template(scope)
    if (
        error_code is None
        and status_code == HTTPStatus.OK
        and template in _HEALTH_ROUTES
    ):
        return
    event = (
        'http.request.completed'
        if error_code is None
        else 'http.request.failed'
    )
    logger.bind(
        event=event,
        method=scope['method'],
        route=template,
        status_code=status_code,
        duration_ms=duration_ms,
        error_code=error_code,
    ).log('INFO' if error_code is None else 'ERROR', event)
