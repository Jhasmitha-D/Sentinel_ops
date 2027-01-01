"""Signals a job handler can raise."""


class RetryLater(Exception):
    """Put the job back without using up an attempt, for example while a scanner is down or a cap is reached."""

    def __init__(self, delay_seconds: int, reason: str) -> None:
        super().__init__(reason)
        self.delay_seconds = delay_seconds


class PermanentFailure(Exception):
    """Fail the job now. Retrying cannot help."""
