# ADR-0027 — WhatsApp is a notification channel behind a vendor-neutral port, unconfigured by default

Status: Accepted — founder sign-off 2026-09-22
Date: 2026-09-22
Decides: how an outbound WhatsApp channel is added, and what the platform may claim when none is configured
Reaffirms: ADR-0020 (honest, evidence-based delivery state); ADR-0006 (important events go through the
transactional outbox); ADR-0013 (authority is registered codenames, never a channel name); the rule that
no vendor name appears in `domains/` or `platform_core/` (`../architecture/12-INTEGRATIONS-AND-PROVIDERS.md`
section 4)
Relates to: `../architecture/08-NOTIFICATIONS.md` section 4 (channels list WhatsApp as "Future — only via
an approved Business integration; not assumed available"), section 10;
`../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` section 2 (ports and adapters) and section 3
(per-school credential resolution)
Traces to: MASTER_PRODUCT_SPEC.md — NOTIFICATIONS AND COMMUNICATION, INTEGRATIONS AND PROVIDERS
Companion to: `../testing/SECURITY_TEST_REGISTER.md` SEC-054, SEC-058, SEC-059 and the new SEC-069

## Context

The staff-invitation flow already delivers by email through the security-email port
(`platform_core/identity/security_email.py`, ADR-0020). A school owner needs a second, immediate route to
share an invitation with staff: many recipients in the target market are reached by WhatsApp far more
reliably than by email, so an invitation link that can be forwarded over WhatsApp is a real operational
need, not a convenience.

Two different things are easily confused, and the confusion is what this ADR prevents.

The first is *sharing a link the owner already holds*. The owner, in their own browser, can open their
own WhatsApp and send the invitation link to a recipient. The platform sends nothing; it merely formats a
link. This works today with no provider, no contract and no credential, and it makes no delivery claim.

The second is *the platform sending a WhatsApp message on the school's behalf*. That needs an approved
WhatsApp Business integration, per-deployment (and possibly per-school) credentials, a cost and consent
model, and an adapter. `08-NOTIFICATIONS.md` section 4 marks that channel "Future" and "not assumed
available". Nothing in the repository provides it, and a build must not pretend otherwise.

`SEC-054` already states the governing rule for the second case: "Missing provider configuration fails
loudly and visibly, never silently succeeds". This ADR applies it to WhatsApp.

## Decision

### 1. WhatsApp is a channel, not a vendor

The channel is named for what it is (WhatsApp), and the port is vendor-neutral. No provider SDK,
provider name, API endpoint or credential name enters `platform_core/` or `domains/`
(`12-INTEGRATIONS-AND-PROVIDERS.md` section 4). Adapters live outside the kernel and are selected by
deployment configuration, exactly as for email, SMS and push.

### 2. No WhatsApp provider is enabled by default, and the default is honest

`platform_core/notifications/channels.py` defines the `WhatsAppProvider` port, the `WhatsAppMessage`
value and a `NotificationDeliveryState` vocabulary that includes an explicit `UNCONFIGURED` state.
`default_whatsapp_provider()` returns the `UnconfiguredWhatsAppProvider`, which sends nothing and
reports `UNCONFIGURED`. It must never report `SUBMITTED`, `PROVIDER_ACCEPTED` or `DELIVERED`, because
nothing was sent, and `UNCONFIGURED` is kept distinct from `FAILED`: an outage and an unmade operator
decision are different facts and call for different responses.

### 3. Sharing a link is a client action that makes no delivery claim

The interim mechanism is a click-to-share link: the server returns the invitation's own URL and the
browser opens the owner's WhatsApp with a prefilled message. The platform does not send the message, does
not observe it, and does not record it as delivered. The owner UI states what actually happened - the
invitation was created and the link can be shared - rather than implying the recipient received it.

### 4. Delivery state stays evidence-honest (ADR-0020)

When an adapter exists, its result is surfaced honestly: a successful provider hand-off is a submission,
never a delivery, unless the provider measurably confirms delivery. `NotificationDeliveryState` mirrors
the security-email vocabulary for that reason. An `UNCONFIGURED` or `FAILED` result is shown to the
operator, never swallowed.

### 5. The port is a seam; the notifications module remains the orchestrator

This ADR does not implement the notifications module, channel preferences, quiet hours, cost caps or the
transactional outbox (`08-NOTIFICATIONS.md`, ADR-0006). It defines the channel contract so that the
module, when it lands, has one place to reach WhatsApp and one honest state to record. The first consumer
of this port is that module; no business domain may call a WhatsApp vendor directly.

### 6. Enabling a provider is a deliberate, separately reviewed act

Turning on an approved WhatsApp Business integration requires: a deployment (and, where relevant, a
school) credential resolved through the port's existing rules; the adapter's own contract tests; and the
obligations in `SEC-058`, `SEC-059` and `SEC-069`. Registering the port does not register a provider, and
this ADR enables no domain to send WhatsApp.

## Consequences

Positive:

- The owner gets a working, immediate way to share an invitation over WhatsApp today, with no provider,
  contract or credential, and with no false delivery claim.
- The channel contract exists before any provider, so the notifications module and a future adapter have
  one seam and one honest state vocabulary to build on.
- An unconfigured channel is visible, not silent, satisfying `SEC-054` by construction rather than by
  operator discipline.

Negative, and accepted:

- The in-tree `UnconfiguredWhatsAppProvider` does not send anything; automated WhatsApp sending remains
  unavailable until an approved Business provider is configured. This ADR records that limit rather than
  hiding it.
- A second delivery-state vocabulary now exists beside the security-email one. They are kept aligned by
  value; unifying them belongs with the notifications module, not here.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Send WhatsApp from the server using a personal/unofficial gateway | Not an approved Business integration; no consent, cost or delivery evidence; `08-NOTIFICATIONS.md` section 4 excludes it |
| Treat click-to-share as a delivery and mark the invitation "sent via WhatsApp" | The platform sent nothing and observed nothing; that is exactly the false delivery state ADR-0020 forbids |
| Report `SUBMITTED` when no provider is configured | Silently succeeds, contradicting `SEC-054`; the owner would believe a message was sent |
| Fold WhatsApp into the existing email port | Channels have different semantics, costs and guarantees; `08-NOTIFICATIONS.md` section 4 decomposes them for that reason |
| Build a provider adapter now and leave it dormant | Would couple the kernel to an unapproved vendor and ship an untested path; a later, separately reviewed act should add the adapter |
| Name the port after a vendor | A permanent coupling the swap rule exists to prevent; the port is named for the channel |

## Verification

Register row SEC-069 in `../testing/SECURITY_TEST_REGISTER.md` carries the automated obligation; this
section states the properties a reviewer must observe.

- No provider SDK, provider name or credential name appears in `platform_core/` or `domains/` for the
  WhatsApp channel; the only in-tree implementation is the vendor-neutral unconfigured provider
  (SEC-069; `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` section 4).
- With no provider configured, delivering a message reports `UNCONFIGURED` and never `SUBMITTED`,
  `PROVIDER_ACCEPTED` or `DELIVERED` (SEC-069; SEC-054).
- A provider result is surfaced to the caller unchanged and honestly; a submission is never recorded as a
  delivery (SEC-069; ADR-0020).
- The click-to-share path is a client-side navigation; the server records no delivery and makes no send
  claim (SEC-069).
