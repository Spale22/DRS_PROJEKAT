from typing import Any, Mapping, Optional
from uuid import uuid4

from flask import Flask, Response, current_app, g, jsonify
from marshmallow import ValidationError as SchemaValidationError
from werkzeug.exceptions import HTTPException

from backend.services.errors import (
    Conflict,
    Forbidden,
    NotFound,
    Unavailable,
    ValidationError,
)
from backend.services.authentication import TokenExpired, Unauthenticated
from backend.services.login import InvalidCredentials, LoginThrottled


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "too_many_requests",
    500: "internal_error",
    503: "unavailable",
}


def error_response(
    status: int, code: str, message: str, fields: Optional[Mapping[str, Any]] = None
) -> Response:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields:
        error["fields"] = dict(fields)
    response = jsonify(error=error, request_id=g.request_id)
    response.status_code = status
    return response


def register_error_handlers(app: Flask) -> None:
    @app.before_request
    def assign_request_id() -> None:
        g.request_id = uuid4().hex

    @app.after_request
    def attach_request_id(response: Response) -> Response:
        response.headers["X-Request-ID"] = g.request_id
        return response

    @app.errorhandler(ValidationError)
    def handle_validation(error: ValidationError) -> Response:
        return error_response(422, "validation_error", str(error), error.fields)

    @app.errorhandler(SchemaValidationError)
    def handle_schema_validation(error: SchemaValidationError) -> Response:
        fields = (
            error.messages
            if isinstance(error.messages, dict)
            else {"_schema": error.messages}
        )
        return error_response(422, "validation_error", "Invalid request data.", fields)

    def register_application_error(error_type: type, status: int) -> None:
        @app.errorhandler(error_type)
        def handle_error(error: Exception) -> Response:
            return error_response(status, _HTTP_CODES[status], str(error))

    register_application_error(NotFound, 404)
    register_application_error(Forbidden, 403)
    register_application_error(Conflict, 409)
    register_application_error(Unavailable, 503)
    register_application_error(Unauthenticated, 401)

    @app.errorhandler(TokenExpired)
    def handle_token_expired(error: TokenExpired) -> Response:
        return error_response(401, "token_expired", str(error))

    @app.errorhandler(InvalidCredentials)
    def handle_credentials(error: InvalidCredentials) -> Response:
        return error_response(401, "invalid_credentials", str(error))

    @app.errorhandler(LoginThrottled)
    def handle_throttled(error: LoginThrottled) -> Response:
        response = error_response(429, "too_many_requests", str(error))
        body = response.get_json()
        body["error"]["retry_after_seconds"] = error.retry_after_seconds
        response.set_data(app.json.dumps(body))
        response.headers["Retry-After"] = str(error.retry_after_seconds)
        return response

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException) -> Response:
        response = error.get_response()
        status = response.status_code
        body = error_response(status, _HTTP_CODES.get(status, "http_error"), error.name)
        response.set_data(body.get_data())
        response.content_type = body.content_type
        return response

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception) -> Response:
        current_app.logger.error(
            "Unhandled %s (request %s)", type(error).__name__, g.request_id
        )
        return error_response(500, "internal_error", "Internal server error.")
