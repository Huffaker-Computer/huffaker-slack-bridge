"""Structured bridge errors. Messages never contain credentials."""

from __future__ import annotations


class BridgeError(Exception):
    """Base error carrying a stable machine-readable code."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "retryable": self.retryable}


class ConfigError(BridgeError):
    pass


class AuthError(BridgeError):
    pass


class AuthorizationError(BridgeError):
    pass


class ValidationError(BridgeError):
    pass


class DisabledError(BridgeError):
    pass


class SlackError(BridgeError):
    pass


class RateLimitError(SlackError):
    pass


class SearchUnavailableError(SlackError):
    pass
