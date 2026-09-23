"""Narrow security-email port for the owner-bootstrap flow (ADR-0025 section 11).

This is deliberately *not* the Notifications module (`docs/architecture/08-NOTIFICATIONS.md`). It is one
abstraction with one purpose: deliver the messages the pre-membership flows need — the initial-owner
invitation, the staff invitation (PD-064), the email-control challenge, and closely related bootstrap
notices. The full notification platform, templates, preferences and channels are a later concern.

Delivery state is honest (ADR-0020). A successful ``send()`` is a *submission*, never a delivery:
``DjangoSecurityEmailProvider`` returns ``SUBMITTED`` (or ``FAILED``) and never ``DELIVERED``, because
the Django email backend does not confirm recipient delivery. ``PROVIDER_ACCEPTED`` and ``DELIVERED``
exist so a future provider that measurably confirms acceptance or delivery can report them; nothing
here invents either.

Secrets never enter a message's audit payload or a log line. The invitation token and the challenge
token live in the message body only, and the caller emits the delivery state, never the body.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from django.conf import settings  # type: ignore[import-untyped]


class DeliveryState(StrEnum):
    """Evidence-honest delivery states (ADR-0020)."""

    PENDING = "pending"
    SUBMITTED = "submitted"
    PROVIDER_ACCEPTED = "provider_accepted"
    DELIVERED = "delivered"
    FAILED = "failed"


class SecurityPurpose(StrEnum):
    """The only purposes this port serves. A message outside this set is not security email."""

    OWNER_INVITATION = "owner_invitation"
    EMAIL_VERIFICATION = "email_verification"
    BOOTSTRAP_NOTICE = "owner_bootstrap_notice"
    STAFF_INVITATION = "staff_invitation"


@dataclass(frozen=True, slots=True)
class SecurityMessage:
    """One security message. ``text_body`` may contain a one-time secret and is never logged."""

    to_email: str
    purpose: SecurityPurpose
    subject: str
    text_body: str


class SecurityEmailProvider(Protocol):
    def send(self, message: SecurityMessage) -> DeliveryState: ...


class DjangoSecurityEmailProvider:
    """The development/test/fallback provider, backed by the configured Django email backend.

    It reports ``SUBMITTED`` on a successful hand-off and ``FAILED`` on any exception. It never reports
    ``DELIVERED``: the backend returning successfully is not confirmation the recipient received it.
    ``PENDING`` is the state before ``send`` is called and is not returned by a send.
    """

    def send(self, message: SecurityMessage) -> DeliveryState:
        from django.core.mail import send_mail  # type: ignore[import-untyped]

        from_address = str(getattr(settings, "DEFAULT_FROM_EMAIL", "") or "no-reply@localhost")
        try:
            sent = send_mail(
                message.subject,
                message.text_body,
                from_email=from_address,
                recipient_list=[message.to_email],
                fail_silently=False,
            )
        except Exception:  # any provider failure is an honest FAILED, never a crash
            return DeliveryState.FAILED
        return DeliveryState.SUBMITTED if sent else DeliveryState.FAILED


_PROVIDER_FACTORY: Callable[[], SecurityEmailProvider] | None = None


def configure_security_email_provider(
    factory: Callable[[], SecurityEmailProvider] | None,
) -> None:
    """Install the deployment's provider factory, or ``None`` to restore the Django fallback.

    The composition root calls this at startup (``config/apps.py``) so no module under
    ``platform_core`` or ``domains`` imports a vendor adapter or names a provider (ARC-003). A test
    resets the seam the same way. The factory is resolved per ``send`` so a runtime settings override
    takes effect without a restart.
    """
    global _PROVIDER_FACTORY
    _PROVIDER_FACTORY = factory


def default_security_email_provider() -> SecurityEmailProvider:
    """The single seam a deployment replaces with its production provider.

    Production object/email provider selection is a deployment/pilot concern (ADR-0025 section 11).
    The composition root installs a factory (``config.ports.email``) that chooses a real provider when
    one is configured; without one the Django backend remains the development and pipeline default.
    """
    if _PROVIDER_FACTORY is not None:
        return _PROVIDER_FACTORY()
    return DjangoSecurityEmailProvider()


def deliver(
    message: SecurityMessage, *, provider: SecurityEmailProvider | None = None
) -> DeliveryState:
    """Submit one security message and return the honest resulting state.

    A caller that needs to record ``PENDING`` does so before calling; this function returns what the
    provider actually did. The message body is never returned, logged or included in an audit payload.
    """
    active = provider if provider is not None else default_security_email_provider()
    return active.send(message)
