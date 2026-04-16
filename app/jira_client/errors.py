from __future__ import annotations

from typing import Any


class JiraClientError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.details = details or {}


class JiraValidationError(JiraClientError):
    pass


class JiraAuthenticationError(JiraClientError):
    pass


class JiraAuthorizationError(JiraClientError):
    pass


class JiraRateLimitError(JiraClientError):
    pass


class JiraServerError(JiraClientError):
    pass

