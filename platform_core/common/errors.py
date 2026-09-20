"""Kernel errors shared by services. HTTP mapping lives at the API boundary."""


class KernelError(Exception):
    code = "error"


class UnboundTenantError(KernelError):
    code = "unbound_tenant"


class TenantMismatchError(KernelError):
    code = "not_found"


class NotFoundError(KernelError):
    code = "not_found"


class ForbiddenError(KernelError):
    code = "forbidden"


class StepUpRequiredError(ForbiddenError):
    """A held permission whose operation needs a fresh authentication confirmation.

    It remains a forbidden outcome - the operation is refused - but carries a distinct code so a client
    can prompt for the confirmation instead of reporting a plain permission failure. It never states
    whether the principal holds the permission beyond what the session already exposes.
    """

    code = "step_up_required"


class UnauthorizedError(KernelError):
    code = "unauthorized"


class ConflictError(KernelError):
    code = "conflict"


class PayloadTooLargeError(KernelError):
    """A declared or streamed request body exceeds the size the route accepts."""

    code = "payload_too_large"


class RateLimitedError(KernelError):
    code = "rate_limited"

    def __init__(self, message: str, *, retry_after_seconds: int = 0) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
