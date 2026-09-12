"""Provider ports for subscription money and usage.

`docs/architecture/12-INTEGRATIONS-AND-PROVIDERS.md` section 4 requires a provider to be reached
through a domain-owned port, never named in core logic. A vendor name in this module is therefore a
build failure (rule R9/ARC-003 scanners watch the core for it), and none appears.

Two ports live here:

``PaymentProvider``
    Every way money can arrive: an automated checkout provider, bank reconciliation, and the manual
    operator-verified settlement this prompt implements (PD-048). The port is deliberately narrow -
    it records what was received, it does not decide whether a payment is true. Verification is a
    separate control-plane act with its own permission (PD-052), because a provider's word and a
    ZayClass operator's verification are different authorities.

``UsageProvider``
    The boundary PD-050 leaves open. Metering is deferred and no implementation exists, so the only
    honest answer to "how many students are active" is *unavailable*. The signature returns
    ``None`` rather than ``0`` for exactly that reason: 0 is a fact and a query mistake is not.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RecordedPayment:
    """What a provider reports after money is received. It is a claim until an operator verifies it."""

    reference: str
    amount_minor: int
    currency: str
    method: str


class PaymentProvider(Protocol):
    """A source of payment claims.

    ``provider_key`` is a stable, non-vendor identifier stored with a record so the flow that produced
    it is auditable. A concrete provider is wired at the composition root; this module only knows the
    shape.
    """

    provider_key: str

    def is_available(self) -> bool: ...

    def record_payment(
        self,
        *,
        subscription_id: UUID,
        reference: str,
        amount_minor: int,
        currency: str,
        method: str,
    ) -> RecordedPayment: ...


class UsageProvider(Protocol):
    """The approved future usage boundary (PD-050). No implementation ships in Prompt 7.

    When the founder selects a metering model, an adapter satisfies this protocol and the control
    plane reads ``None`` as "unknown" until it does. ``None`` must never be coerced to ``0`` in a
    report.
    """

    def licensed_quantity(self, *, subscription_id: UUID) -> int | None: ...

    def active_usage(self, *, subscription_id: UUID) -> int | None: ...
