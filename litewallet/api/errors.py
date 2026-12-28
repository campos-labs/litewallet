"""Safe HTTP error responses and their OpenAPI contract."""

import json
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import (
    validation_error_definition,
    validation_error_response_definition,
)
from fastapi.utils import is_body_allowed_for_status_code
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

REQUEST_ID_HEADER = {
    'description': 'Server-generated request identifier.',
    'schema': {'type': 'string', 'format': 'uuid'},
}


class ErrorResponse(BaseModel):
    code: str
    detail: str


_HTTP_ERRORS = {
    HTTPStatus.NOT_FOUND: ('not_found', 'Resource not found.'),
    HTTPStatus.METHOD_NOT_ALLOWED: (
        'method_not_allowed',
        'Method not allowed.',
    ),
    HTTPStatus.UNPROCESSABLE_ENTITY: (
        'validation_error',
        'Request validation failed.',
    ),
    HTTPStatus.INTERNAL_SERVER_ERROR: (
        'internal_server_error',
        'An unexpected error occurred.',
    ),
}
_GENERIC_ERROR = ('http_error', 'The request could not be completed.')
# The exception producer supplies public protocol values for these headers.
_SEMANTIC_HEADERS = {
    'Allow': (
        {HTTPStatus.METHOD_NOT_ALLOWED},
        'HTTP methods supported by the resource.',
    ),
    'WWW-Authenticate': (
        {HTTPStatus.UNAUTHORIZED},
        'Public authentication challenge.',
    ),
    'Location': (
        {
            HTTPStatus.MULTIPLE_CHOICES,
            HTTPStatus.MOVED_PERMANENTLY,
            HTTPStatus.FOUND,
            HTTPStatus.SEE_OTHER,
            HTTPStatus.TEMPORARY_REDIRECT,
            HTTPStatus.PERMANENT_REDIRECT,
        },
        'Public redirect target.',
    ),
    'Retry-After': (
        {
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            HTTPStatus.TOO_MANY_REQUESTS,
            HTTPStatus.SERVICE_UNAVAILABLE,
        },
        'Delay in seconds or an HTTP date.',
    ),
}
_MAX_HEADER_LENGTH = 1024
_VALIDATION_REF = '#/components/schemas/HTTPValidationError'
_ERROR_REF = '#/components/schemas/ErrorResponse'


def _error_response(
    status: int, headers: dict[str, str] | None = None
) -> JSONResponse:
    code, detail = _HTTP_ERRORS.get(status, _GENERIC_ERROR)
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(code=code, detail=detail).model_dump(),
        headers=headers,
    )


async def http_error(request: Request, exc: HTTPException) -> Response:
    supplied = {
        name.lower(): value for name, value in (exc.headers or {}).items()
    }
    headers = {}
    for name, (statuses, _) in _SEMANTIC_HEADERS.items():
        value = supplied.get(name.lower())
        if (
            exc.status_code in statuses
            and value
            and len(value) <= _MAX_HEADER_LENGTH
            and value.isascii()
            and value.isprintable()
        ):
            headers[name] = value
    if not is_body_allowed_for_status_code(exc.status_code):
        return Response(status_code=exc.status_code, headers=headers)
    return _error_response(exc.status_code, headers)


async def validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _error_response(HTTPStatus.UNPROCESSABLE_ENTITY)


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return _error_response(HTTPStatus.INTERNAL_SERVER_ERROR)


def error_response_doc(status: int) -> dict[str, Any]:
    """Declare an intentional error response on a FastAPI operation."""
    _, detail = _HTTP_ERRORS.get(status, _GENERIC_ERROR)
    headers = {'X-Request-ID': REQUEST_ID_HEADER}
    for name, (statuses, description) in _SEMANTIC_HEADERS.items():
        if status in statuses:
            headers[name] = {
                'description': description,
                'schema': {'type': 'string'},
            }
    return {'model': ErrorResponse, 'description': detail, 'headers': headers}


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, unexpected_error)
    generate_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = generate_openapi()
        _document_responses(schema)
        return schema

    app.openapi = openapi


def _document_responses(schema: dict[str, Any]) -> None:
    # Keep FastAPI's operation-specific detection of request validation.
    custom_validation = False
    for path in schema['paths'].values():
        for operation in path.values():
            if not isinstance(operation, dict):
                continue
            responses = operation.get('responses', {})
            for response in responses.values():
                if '$ref' not in response:
                    response.setdefault('headers', {}).setdefault(
                        'X-Request-ID', REQUEST_ID_HEADER
                    )
            validation = responses.get('422', {})
            content = validation.get('content', {}).get('application/json', {})
            if content.get('schema') == {'$ref': _VALIDATION_REF}:
                _, detail = _HTTP_ERRORS[HTTPStatus.UNPROCESSABLE_ENTITY]
                content['schema'] = {'$ref': _ERROR_REF}
                validation['description'] = detail
                custom_validation = True

    if custom_validation:
        models = schema['components']['schemas']
        models.setdefault('ErrorResponse', ErrorResponse.model_json_schema())
        for name, default in (
            ('HTTPValidationError', validation_error_response_definition),
            ('ValidationError', validation_error_definition),
        ):
            if (
                models.get(name) == default
                and f'"#/components/schemas/{name}"' not in json.dumps(schema)
            ):
                del models[name]
