# ADR-0005 — Money as integer minor units with explicit currency

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — FINANCE, FINANCIAL SECURITY, INTERNATIONALIZATION, SUBSCRIPTIONS, CORE ENGINEERING REQUIREMENTS

## Context

The platform handles school fee invoices, payments, discounts, scholarships, installments,
expenses, budgets and SaaS subscription billing. It launches in Nigeria in Naira and is required to
"Make language, timezone, date formats and eventually currencies adaptable"
(INTERNATIONALIZATION).

Floating point cannot represent decimal currency amounts exactly, and repeated arithmetic on
percentages — discounts, sibling reductions, proration for per-student subscription periods —
accumulates error. In a fee ledger, that error surfaces as a balance that does not reconcile, which
in a school means an argument with a parent.

A bare decimal without a currency is almost as dangerous: it permits adding Naira to Dollars
silently, which is a defect that stays invisible until the platform has its second currency.

## Decision

Money is represented as a pair: an integer amount in the currency's minor unit, and an ISO 4217
currency code. Implemented as a value object in `platform_core.common.money`.

Rules:

1. Storage is `amount_minor` as a big integer plus `currency` as a three-letter code. Never a
   float. Never a decimal without a currency alongside it.
2. Arithmetic between different currencies raises. There is no implicit conversion.
3. Rounding is explicit at every point where it occurs, with the rounding mode named. Percentage
   operations return a rounded minor-unit amount plus, where relevant, the residual, so allocation
   never loses or invents a unit.
4. Allocation of an amount across lines uses a largest-remainder method so the parts sum exactly to
   the whole. Splitting 100 across 3 gives 34, 33, 33 — not three values that sum to 99.
5. Minor-unit exponent comes from currency metadata, not a hard-coded 2. Zero-decimal currencies
   exist.
6. Display formatting is a presentation concern driven by locale, entirely separate from storage.
7. Historical amounts are never recomputed from a current rate or price. Invoices store the price
   at transaction time (SUBSCRIPTIONS: "Historical invoices preserve price at transaction time").
8. Ledger entries are append-only. Corrections are reversals, never edits
   (FINANCIAL SECURITY: "reversed/voided rather than silently deleted").

## Consequences

Positive:

- Exact arithmetic. A ledger that reconciles to the unit.
- Multi-currency support becomes additive rather than a migration, satisfying the
  internationalization requirement without building currency conversion now.
- Currency mismatches fail loudly at the point of the mistake rather than producing a plausible
  wrong number. This also blocks a real fraud vector: cross-currency amount confusion in payment
  verification (`../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §6).
- Rounding is auditable because it is explicit and localized.

Negative, and accepted:

- More ceremony than a decimal field. Every amount carries a currency; every arithmetic site is
  deliberate. This is the intended friction.
- Two columns per amount, and slightly more verbose queries. Aggregation must group by currency,
  which is correct behaviour rather than overhead.
- Developers unfamiliar with the pattern will initially reach for arithmetic that the value object
  refuses. That refusal is the feature.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Float | Cannot represent decimal amounts exactly. Unacceptable for money, unconditionally |
| `Decimal` alone, no currency | Permits silent cross-currency addition; blocks the internationalization requirement |
| `Decimal` with a separate currency column, no value object | Correctness depends on every developer remembering to check currency at every call site. The value object makes it structural |
| Store in major units with decimals | Reintroduces rounding ambiguity at every multiplication and division |
| A full accounting library and double-entry system | The spec says "Use 'operating surplus/deficit' appropriately unless implementing a complete accounting system" (SCHOOL OWNER). Full double-entry is out of scope for V1; the append-only ledger leaves the door open |

## Verification

- Currency mismatch in any arithmetic operation raises.
- Percentage discount allocation across invoice lines sums exactly to the intended total.
- Round-trip through storage preserves the exact amount.
- No float type appears in any money field, enforced by a schema test.
- A price change to a fee structure or subscription plan does not alter any already-issued invoice.
- Zero-decimal currency handling is correct.
