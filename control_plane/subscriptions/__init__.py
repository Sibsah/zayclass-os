"""Prompt 7: subscriptions and billing, owned by the control plane.

Per PD-049 the canonical location for this module is `control_plane/subscriptions`, not
`domains/subscriptions`: a subscription bills a whole school and is administered by ZayClass operators,
so it is a control-plane concern and not a tenant business domain. Placing it here is not a tactic to
avoid the tenant-business gates; it is the architecture's own answer, and the business-domain
obligations that do not apply are recorded in `docs/PRODUCT_DECISIONS.md` PD-049 rather than quietly
dropped.
"""
