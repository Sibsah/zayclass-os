# 11 — Subscription Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SUBSCRIPTIONS, PLATFORM/PROGRAMMER DASHBOARD, FEATURE FLAGS, FINANCIAL SECURITY

## 1. Requirement

"Support: Per-student plans, Fixed plans, Enterprise plans, Monthly/termly/yearly/custom periods
where business requires, Trials, Discounts, Credits, Grace period, Suspension, Renewal,
Cancellation. Historical invoices preserve price at transaction time. Do not mix school SaaS
subscription money with parent school-fee money." (SUBSCRIPTIONS)

The last sentence is the architectural constraint. PD-021 restates it. Two financial domains,
never one.

## 2. Separation from school fees

| | School fees | SaaS subscription |
|---|---|---|
| Payer | Parent or guardian | School or organization |
| Payee | The school | The platform operator |
| Location | `domains/finance`, tenant-scoped | `control_plane/subscriptions`, platform-scoped |
| Authorization | School permissions | Platform permissions |
| Provider account | The school's merchant account | The platform's merchant account |
| Reporting | Owner and bursar dashboards | Platform dashboard |
| Reconciliation | Separate | Separate |

No shared table, no shared service, no shared provider credential, no report that sums across
both. A school's fee revenue is not platform revenue, and confusing them would be a serious
accounting defect as well as a spec violation.

## 3. Plans and entitlements

```mermaid
graph LR
    P["Plan"] --> E["PlanEntitlement: module_key, quota"]
    P --> S["Subscription per school"]
    S --> PR["SubscriptionPeriod"]
    S --> I["SaaSInvoice"]
    I --> PM["SaaSPayment"]
    S --> U["UsageSnapshot"]
    S --> R["ReminderLog"]
    S --> EO["EntitlementOverride"]
    S --> CA["SubscriptionCapacityAdjustment (PD-055)"]
```

| Pricing model | Basis |
|---|---|
| Per-student | Metered active student count for the period |
| Fixed | Flat amount per period regardless of size |
| Enterprise | Negotiated, may combine fixed and metered with custom terms |

Entitlements are the bridge to feature flags: a plan grants module keys with optional quotas.
`EntitlementOverride` allows a per-school exception — a pilot module, a temporary enterprise
feature, a beta — without inventing a bespoke plan per customer, which is what
"Future modules and providers should not require school-specific backend code forks" (PD-026)
demands.

Student capacity is a separate commercial entitlement (PD-055). The licensed quantity a subscription
records is the capacity the school purchased or was approved for, not metered usage, and the school is
not charged per registration. Capacity changes are append-only and reason-mandatory under
`platform.adjust_subscription_entitlement` (`../security/PERMISSION-MATRIX.md` §14): an
addition/extension is recorded as a delta and a correction of an erroneous entitlement is recorded as a
restatement, and the two are never silently interchanged. `Subscription.licensed_quantity` is the
authoritative current effective capacity that runtime enforcement reads directly; the immutable
adjustment rows explain that value rather than requiring a consumer to sum the history. `UsageSnapshot`
remains the deferred seam through which Student/Enrollment will later supply an authoritative count
(PD-050).

## 4. Metering

Per-student pricing requires a defensible count. Ambiguity here becomes a billing dispute.

- `UsageSnapshot` captures active student count, active staff count and storage bytes on a daily
  schedule.
- "Active" is defined as an enrollment with active status in the school's current session. The
  precise definition is a business decision with revenue impact and is flagged in
  `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` (item C-05): whether a student who withdraws mid-term is
  billable for that period, and whether the billed figure is the period maximum, the period
  average, or the count at period end.
- Snapshots are immutable. An invoice references the snapshots it was derived from, so the school
  can be shown exactly how the figure arose.

## 5. Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Trial
    Trial --> Active: first payment
    Trial --> Cancelled: trial expires unconverted
    Active --> PastDue: invoice overdue
    PastDue --> Active: payment received
    PastDue --> Grace: grace period begins
    Grace --> Active: payment received
    Grace --> Suspended: grace exhausted
    Suspended --> Active: payment received and reactivated
    Suspended --> Cancelled: terminated
    Active --> Cancelled: school cancels
    Cancelled --> [*]
```

All transitions are audited. Automatic transitions run in scheduled jobs with idempotent
processing so a retried job cannot double-advance a subscription or issue two invoices for one
period (ACID: "Duplicate subscription operations").

Trials are time-limited and entitlement-limited, and trial expiry does not delete data.

## 6. Invoicing and payment

- SaaS invoice lines record `price_at_transaction_minor`, satisfying "Historical invoices
  preserve price at transaction time" (SUBSCRIPTIONS). A later price change never rewrites
  history.
- Payments are verified server-side through the platform's own payment provider account, with
  signed webhooks and idempotency keyed on provider event id
  (`12-INTEGRATIONS-AND-PROVIDERS.md` §6). "Browser 'success' is never sufficient proof"
  (FINANCE) applies identically here.
- Credits and discounts are explicit records applied as lines, never silent amount edits.
- Reversals and voids replace deletion, consistent with the financial integrity rule.
- Manual payment recording — bank transfer, cash — is supported because it reflects reality in
  this market, and it is a sensitive, step-up protected, audited action with a required
  reference.

PD-048 makes manual operator verification the first implementation of the provider port. A recorded
payment is a *claim*: it is not money and it activates nothing. A second platform operator holding
`platform.verify_subscription_payment` — an authority distinct from
`platform.record_subscription_payment` (PD-052) — marks it verified, stamping verifier identity and
time. Verification is idempotent and concurrency-safe: re-verifying an already-verified payment
returns it unchanged and extends nothing. Reversal and correction are controlled state transitions
that preserve the row (ADR-0017), never deletes; reversal is a third authority,
`platform.reverse_subscription_payment`, so a principal who may verify is not thereby able to undo
money that was declared true. A client-supplied `paid=true` or `verified=true` field has no code
path: it is ignored, and the only path from claim to money is the verifier's row. Only the
append-only half of "audited action" is deferred with the audit kernel: `platform_core.audit` is not
installed yet (`../testing/APPLICABILITY.md` §4). The required human reason is captured now and stored
on the payment row — `recording_reason` for recording and `reversal_reason` for reversal, which
10-AUDIT §5 names reason-mandatory — and must be forwarded to the ledger when it is installed; the
`[R]` marker is not dropped while the kernel is absent (`../security/PERMISSION-MATRIX.md` §14 note 6).

## 7. Suspension: what it may and may not do

This is the highest-risk area in the subscription domain, because a billing mechanism is being
allowed to restrict access to a school's own academic records.

Permitted on suspension:

- Block interactive login for staff, students and guardians
- Block new writes across gated modules
- Display a clear billing notice to authorized administrators
- Restrict API access for gated modules

Forbidden on suspension:

- Deleting or corrupting any tenant data
- Deleting backups
- Altering results, publications or financial records
- Removing audit history
- Blocking the school's ability to request an export of its own data
- Silently disabling security controls

Recommendation requiring product sign-off, logged as item C-06: a school should retain read
access to already-published academic results and the ability to export its own data even while
suspended. Withholding a child's published report card over the school's unpaid platform invoice
is a reputational and possibly legal risk that a payment-status flag should not be able to
create. This is a business decision, and the architecture supports either policy — but the safer
default is recommended explicitly rather than left to whoever writes the gating code.

## 8. Feature flags and entitlement resolution

Resolution order for "may this school use module X?":

1. Kill switch — platform-wide disable for an incident or a broken release
2. Entitlement override for this school
3. Plan entitlement
4. Default off

Evaluated before permission checks (`05-AUTHORIZATION.md` §10), cached per school with explicit
invalidation on change, and audited when changed.

Disabling a module hides and gates it. It never deletes the underlying records, so re-enabling
restores rather than rebuilds.

## 9. Control plane surfaces

The platform dashboard shows, per school, the full list the spec enumerates: status, onboarding
progress, active student and staff counts, plan, price, amount paid, outstanding amount, start
and end dates, months purchased, renewal date, grace period, trial state, enabled modules,
storage quota, domain, integrations, support tickets and operational health
(PLATFORM/PROGRAMMER DASHBOARD).

Operations provided: automatic renewal reminders, manual send-payment-reminder with reminder
history, invoice and receipt management, plan and module configuration, tenant provisioning,
domain configuration, branding assistance, feature flags and support tooling.

Every one of these is a platform permission, individually granted. Access to subscription and
billing data does not confer access to tenant academic or personal data
(`05-AUTHORIZATION.md` §9, PD-022).

## 10. Testing obligations

| Test | Asserts |
|---|---|
| Domain separation | No query or report joins school fees with SaaS revenue |
| Price history | Changing a plan price does not alter issued invoices |
| Metering determinism | Same snapshots yield the same invoice figure |
| Lifecycle idempotency | Repeated scheduled runs do not double-advance or double-invoice |
| Webhook idempotency | Replayed SaaS payment webhook credits once |
| Grace handling | Grace expiry suspends exactly once, and is reversible on payment |
| Suspension safety | Suspension deletes nothing and preserves audit and backups |
| Export during suspension | The school can still request its own data export |
| Entitlement gating | Disabled module refuses operations even with permission held |
| Re-enable | Re-enabling a module restores prior records intact |
| Kill switch | Platform disable overrides all entitlements |
| Platform permission isolation | Billing access grants no tenant data access |
| Manual payment | Requires step-up, a reference, and produces an audit record |
| Trial expiry | No data loss on expiry |
