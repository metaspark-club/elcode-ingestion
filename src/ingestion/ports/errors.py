"""Errors exposed by model and file ports."""


class ModelError(Exception):
    """A model failure, with an indication of whether retrying may help."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class FileUnreadableError(Exception):
    """A file could not be read."""


class FileTooLargeError(Exception):
    """A file exceeds the caller's size limit."""
