"""Domain exceptions for service layer (framework-agnostic)."""


class ServiceError(Exception):
    """Base domain error raised by business logic services."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnauthorizedError(ServiceError):
    """Raised when credentials are invalid."""


class ForbiddenError(ServiceError):
    """Raised when a user lacks permission for a requested operation."""


class NotFoundError(ServiceError):
    """Raised when a target entity does not exist."""


class ConflictError(ServiceError):
    """Raised on uniqueness or state-transition conflicts."""


class ValidationError(ServiceError):
    """Raised when a business rule validation fails."""
