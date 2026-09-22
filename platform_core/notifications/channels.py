"""Vendor-neutral notification-channel ports (ADR-0027).

This module is the *contract* only. No adapter, vendor SDK or network call lives here or anywhere in
``platform_core`` / ``domains`` - an adapter is registered by a deployment and reached through this port
(`docs/architecture/12-INTEGRATIONS-AND-PROVIDERS.md` section 2 and section 4). The single implementation
in the tree is the explicitly-unconfigured provider, whose only job is to report, honestly, that nothing
was sent.

``deliver_whatsapp`` mirrors the security-email seam: a caller submits a message and receives the
honest state. A submission is never a delivery (ADR-0020), and an unconfigured channel is its own
visible state rather than a silent success (SEC-054, SEC-069).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

__all__ = [
    "NotificationDeliveryState",
    "UnconfiguredWhatsAppProvider",
    "WhatsAppMessage",
    "WhatsAppProvider",
    "deliver_whatsapp",
    "default_whatsapp_provider",
]


class NotificationDeliveryState(StrEnum):
    """Honest channel-delivery states.

    ``UNCONFIGURED`` is deliberately distinct from ``FAILED``: a provider that is down is an incident,
    while a channel with no provider configured needs an operator decision. Neither is ever
    ``SUBMITTED`` or ``DELIVERED``.
    """

    PENDING = "pending"
    SUBMITTED = "submitted"
    PROVIDER_ACCEPTED = "provider_accepted"
    DELIVERED = "delivered"
    FAILED = "failed"
    UNCONFIGURED = "unconfigured"


@dataclass(frozen=True, slots=True)
class WhatsAppMessage:
    """One WhatsApp message. ``text_body`` may contain a one-time link and is never logged."""

    to_phone: str
    text_body: str


class WhatsAppProvider(Protocol):
    """The port a deployment implements behind an approved WhatsApp Business integration.

    The protocol is intentionally tiny and vendor-neutral: the port is named for the channel, not the
    provider, so an adapter can be swapped without a caller or a domain changing.
    """

    def send(self, message: WhatsAppMessage) -> NotificationDeliveryState: ...


class UnconfiguredWhatsAppProvider:
    """The provider installed when no WhatsApp Business integration is configured (ADR-0027).

    It never sends and never returns a success-shaped state, so an operator who has not configured a
    provider sees that the message was not sent rather than a silent success.
    """

    def send(self, message: WhatsAppMessage) -> NotificationDeliveryState:
        return NotificationDeliveryState.UNCONFIGURED


def default_whatsapp_provider() -> WhatsAppProvider:
    """The single seam a deployment replaces with an approved Business provider."""
    return UnconfiguredWhatsAppProvider()


def deliver_whatsapp(
    message: WhatsAppMessage, *, provider: WhatsAppProvider | None = None
) -> NotificationDeliveryState:
    """Submit one WhatsApp message and return the honest resulting state."""
    active = provider if provider is not None else default_whatsapp_provider()
    return active.send(message)
