"""Outbound WhatsApp is a vendor-neutral channel that is honest about not being configured.

SEC-069: an outbound WhatsApp message is sent only through the vendor-neutral ``WhatsAppProvider``
port, with no vendor SDK or provider name in ``platform_core/`` or ``domains/``; with no provider
configured the default reports ``UNCONFIGURED`` and never ``SUBMITTED``, ``PROVIDER_ACCEPTED`` or
``DELIVERED``; a provider's result is surfaced unchanged and honestly; and the click-to-share path is a
client navigation the server does not record as a delivery.
ADR-0027: the channel contract exists before any provider and enables no domain to send WhatsApp.
"""

from __future__ import annotations

from platform_core.notifications.channels import (
    NotificationDeliveryState,
    UnconfiguredWhatsAppProvider,
    WhatsAppMessage,
    default_whatsapp_provider,
    deliver_whatsapp,
)


def _message() -> WhatsAppMessage:
    return WhatsAppMessage(to_phone="+2348000000000", text_body="a single-use link")


def test_default_provider_is_unconfigured_and_reports_unconfigured() -> None:
    """The in-tree default sends nothing and says so; it never reads as a silent success."""
    assert isinstance(default_whatsapp_provider(), UnconfiguredWhatsAppProvider)
    assert deliver_whatsapp(_message()) is NotificationDeliveryState.UNCONFIGURED


def test_unconfigured_provider_never_reports_a_success_shaped_state() -> None:
    state = UnconfiguredWhatsAppProvider().send(_message())

    assert state is NotificationDeliveryState.UNCONFIGURED
    assert state not in {
        NotificationDeliveryState.SUBMITTED,
        NotificationDeliveryState.PROVIDER_ACCEPTED,
        NotificationDeliveryState.DELIVERED,
    }


def test_a_submission_is_surfaced_unchanged_and_not_as_a_delivery() -> None:
    """A provider hand-off is a submission; the seam does not upgrade it to a delivery (ADR-0020)."""

    class _AcceptingProvider:
        def send(self, message: WhatsAppMessage) -> NotificationDeliveryState:
            return NotificationDeliveryState.PROVIDER_ACCEPTED

    state = deliver_whatsapp(_message(), provider=_AcceptingProvider())

    assert state is NotificationDeliveryState.PROVIDER_ACCEPTED
    assert state is not NotificationDeliveryState.DELIVERED


def test_a_provider_failure_is_surfaced_as_failed_not_delivered() -> None:
    class _FailingProvider:
        def send(self, message: WhatsAppMessage) -> NotificationDeliveryState:
            return NotificationDeliveryState.FAILED

    state = deliver_whatsapp(_message(), provider=_FailingProvider())

    assert state is NotificationDeliveryState.FAILED
    assert state is not NotificationDeliveryState.DELIVERED
