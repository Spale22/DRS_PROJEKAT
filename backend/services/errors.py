from typing import Mapping, Optional


class ApplicationError(Exception):
    """A use-case failure with a message safe to return to the client."""


class NotFound(ApplicationError):
    pass


class Forbidden(ApplicationError):
    pass


class Conflict(ApplicationError):
    pass


class Unavailable(ApplicationError):
    pass


class ValidationError(ApplicationError):
    def __init__(
        self, message: str, fields: Optional[Mapping[str, str]] = None
    ) -> None:
        super().__init__(message)
        self.fields = dict(fields or {})
