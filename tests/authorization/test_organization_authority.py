"""Owner authority, plane separation and activation-code neutrality for the organization domain.

PRM-067  - a platform principal is not a tenant staff principal; platform authority yields no
           membership, role assignment or tenant permission.
PRM-069  - the identity planes do not collapse into one account.
PRM-075  - owner authority is established only through an active membership and a role assignment
           carrying registered codenames, never a flag, a role name or a code.
PRM-076  - provisioning and a pending invitation create no usable owner authority.
PRM-077  - redeeming a School Activation Code is authorization-neutral.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import Plan
from domains.organization import services
from domains.organization.roles import OWNER_ROLE_NAME, OWNER_ROLE_TEMPLATE_ID
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.authorization.policies import Principal, load_platform_permissions
from platform_core.common.errors import ForbiddenError, NotFoundError, StepUpRequiredError
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, User
from platform_core.tenancy.context import TenantContext
from platform_core.tenancy.models import School
from tests.organization.support import (
    NOW,
    UNUSABLE,
    bind,
    grant_role,
    make_school,
    make_user,
    member,
    permissions_for,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

PROVISION = "platform.provision_tenant"
OTHER_PLATFORM = "platform.view_tenant_directory"
CONFIGURE = "organization.configure_school"
VIEW = "organization.view_school_profile"


def _provision(actor: Principal | None = None) -> services.ProvisionedSchool:
    if actor is None:
        actor, _ = platform_actor(PROVISION)
    return services.provision_school_with_owner_invitation(
        actor,
        name="Provisioned School",
        slug=f"prov-{uuid4().hex[:10]}",
        recipient_email="owner@example.com",
        reason="initial provisioning",
        now=NOW,
    )


def _accepted_owner() -> tuple[services.ProvisionedSchool, User, SchoolMembership]:
    provisioned = _provision()
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        services.accept_owner_invitation(principal, token=provisioned.token, now=NOW)
        membership = SchoolMembership.objects.get(user=user, school_id=provisioned.school.id)
    return provisioned, user, membership


def _tenant_counts(school_id: object) -> tuple[int, int]:
    bind(school_id)  # type: ignore[arg-type]
    try:
        members = SchoolMembership.objects.filter(school_id=school_id).count()
        assignments = RoleAssignment.objects.count()
    finally:
        bind(None)
    return members, assignments


# --------------------------------------------------------------------------------------------------
# PRM-075: authority is the registered codenames, not a name or a flag
# --------------------------------------------------------------------------------------------------


def test_owner_authority_requires_an_active_membership(django_tx: None) -> None:
    """PRM-075: holding the codename is not enough; an active membership is required."""
    school = make_school(f"active-{uuid4().hex[:8]}")
    with tenant_scope(school.id):
        without = make_user()
        with pytest.raises(ForbiddenError):
            services.configure_school(
                tenant_actor(without, school.id, frozenset({CONFIGURE})),
                now=NOW,
                name="No membership",
            )

        inactive_user = make_user()
        inactive = member(inactive_user, school.id, status=SchoolMembership.Status.INACTIVE)
        with pytest.raises(ForbiddenError):
            services.configure_school(
                tenant_actor(inactive_user, school.id, frozenset({CONFIGURE}), membership=inactive),
                now=NOW,
                name="Inactive membership",
            )

        active_user = make_user()
        active = member(active_user, school.id)
        result = services.configure_school(
            tenant_actor(active_user, school.id, frozenset({CONFIGURE}), membership=active),
            now=NOW,
            name="Active membership",
        )
    assert result.name == "Active membership"


def test_authority_comes_from_codenames_not_the_role_name(django_tx: None) -> None:
    """PRM-075: a role named "School owner" carrying no permissions grants nothing, and a differently
    named role carrying the codename grants it."""
    school = make_school(f"names-{uuid4().hex[:8]}")
    user = make_user()
    membership = member(user, school.id)
    grant_role(membership, (), name=OWNER_ROLE_NAME)
    assert permissions_for(membership) == frozenset()
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.configure_school(
            tenant_actor(user, school.id, frozenset(), membership=membership),
            now=NOW,
            name="Named owner without codename",
        )

    other = make_user()
    other_membership = member(other, school.id)
    grant_role(other_membership, (CONFIGURE,), name="Ordinary operators")
    assert permissions_for(other_membership) == frozenset({CONFIGURE})
    with tenant_scope(school.id):
        result = services.configure_school(
            tenant_actor(
                other, school.id, permissions_for(other_membership), membership=other_membership
            ),
            now=NOW,
            name="Codename holds",
        )
    assert result.name == "Codename holds"


# --------------------------------------------------------------------------------------------------
# PRM-076: provisioning and a pending invitation create no usable authority
# --------------------------------------------------------------------------------------------------


def test_provisioning_creates_no_owner_authority(django_tx: None) -> None:
    """PRM-076: the provisioning transaction creates a pending invitation and nothing usable."""
    actor, _ = platform_actor(PROVISION)
    before_platform = PlatformPrincipal.objects.count()
    provisioned = _provision(actor)
    assert PlatformPrincipal.objects.count() == before_platform
    members, assignments = _tenant_counts(provisioned.school.id)
    assert (members, assignments) == (0, 0)
    assert provisioned.invitation.status == provisioned.invitation.Status.PENDING


def test_a_pending_invitation_authorizes_no_tenant_operation(django_tx: None) -> None:
    """PRM-076: verifying a pending invitation proves the identifier and grants nothing."""
    provisioned = _provision()
    recipient = make_user("owner@example.com")
    principal = tenant_actor(recipient, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        invitation = services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)
        assert invitation.id == provisioned.invitation.id
        assert SchoolMembership.objects.filter(user=recipient).count() == 0
        assert RoleAssignment.objects.count() == 0
        with pytest.raises(ForbiddenError):
            services.configure_school(
                tenant_actor(recipient, provisioned.school.id, frozenset({CONFIGURE})),
                now=NOW,
                name="Pending invitation authority",
            )


def test_acceptance_establishes_the_owner_through_membership_and_role(django_tx: None) -> None:
    """PRM-075/PRM-076: acceptance is the only path, creating exactly a membership + assignment."""
    provisioned, user, membership = _accepted_owner()
    assert membership.status == SchoolMembership.Status.ACTIVE
    members, assignments = _tenant_counts(provisioned.school.id)
    assert (members, assignments) == (1, 1)
    permissions = permissions_for(membership)
    assert CONFIGURE in permissions
    with tenant_scope(provisioned.school.id):
        result = services.configure_school(
            tenant_actor(user, provisioned.school.id, permissions, membership=membership),
            now=NOW,
            name="Accepted owner renamed",
        )
    assert result.name == "Accepted owner renamed"


def test_the_owner_template_is_a_system_template() -> None:
    """The authority every acceptance relies on is the seeded system template, by codenames."""
    template = Role.objects.filter(id=OWNER_ROLE_TEMPLATE_ID).first()
    assert template is not None
    assert template.school_id is None and template.is_template is True
    linked = {link.permission_id for link in template.role_permissions.all()}
    assert CONFIGURE in linked and VIEW in linked


# --------------------------------------------------------------------------------------------------
# Provisioning authority is enforced through the real service/policy path
# --------------------------------------------------------------------------------------------------


def _refused_platform_actors() -> list[tuple[str, Principal]]:
    """Platform principals that must not exercise the provisioning authority, and why."""
    without_codename, _ = platform_actor(OTHER_PLATFORM)
    without_mfa, _ = platform_actor(PROVISION, mfa=False)
    stale_step_up, _ = platform_actor(PROVISION, step_up=NOW - timedelta(minutes=10))
    return [
        ("no provisioning codename", without_codename),
        ("no MFA", without_mfa),
        ("stale step-up", stale_step_up),
    ]


def test_provisioning_refuses_a_platform_principal_without_the_codename(django_tx: None) -> None:
    """PRM-076: an ordinary platform principal cannot provision; a school row is not created."""
    before = School.objects.count()
    actor, _ = platform_actor(OTHER_PLATFORM)
    with pytest.raises(ForbiddenError):
        services.provision_school_with_owner_invitation(
            actor,
            name="Denied",
            slug=f"denied-{uuid4().hex[:8]}",
            recipient_email="owner@example.com",
            reason="no provisioning codename",
            now=NOW,
        )
    assert School.objects.count() == before


def test_provisioning_requires_mfa_and_fresh_step_up(django_tx: None) -> None:
    """ADR-0023 section 2: provisioning refuses a principal without MFA or a fresh step-up."""
    without_mfa, _ = platform_actor(PROVISION, mfa=False)
    with pytest.raises(ForbiddenError) as no_mfa:
        _provision(without_mfa)
    assert str(no_mfa.value) == "mfa_required"

    stale_step_up, _ = platform_actor(PROVISION, step_up=NOW - timedelta(minutes=10))
    with pytest.raises(StepUpRequiredError) as no_step_up:
        _provision(stale_step_up)
    assert str(no_step_up.value) == "step_up_required"
    # The freshness demand carries its own code so a client can prompt for a code rather than report
    # a capability denial; the kernel's require_step_up must not collapse to a generic ``forbidden``.
    assert no_step_up.value.code == "step_up_required"


def test_reissue_and_revocation_refuse_every_insufficient_platform_principal(
    django_tx: None,
) -> None:
    """Reissue and revocation carry the same authority gate as provisioning itself."""
    provisioned = _provision()
    for label, actor in _refused_platform_actors():
        with pytest.raises(ForbiddenError):
            services.reissue_owner_invitation(
                actor,
                school_id=provisioned.school.id,
                recipient_email="owner@example.com",
                reason=f"attempted reissue ({label})",
                now=NOW,
            )
    for label, actor in _refused_platform_actors():
        with pytest.raises(ForbiddenError):
            services.revoke_owner_invitation(
                actor,
                school_id=provisioned.school.id,
                invitation_id=provisioned.invitation.id,
                reason=f"attempted revocation ({label})",
                now=NOW,
            )
    with tenant_scope(provisioned.school.id):
        provisioned.invitation.refresh_from_db()
    assert provisioned.invitation.status == provisioned.invitation.Status.PENDING


# --------------------------------------------------------------------------------------------------
# PRM-067 / PRM-069: the two planes stay two
# --------------------------------------------------------------------------------------------------


def test_a_platform_principal_is_not_a_tenant_staff_principal(django_tx: None) -> None:
    """PRM-067: platform authority creates no membership, role assignment or tenant permission, and a
    platform principal is refused a tenant operation."""
    model = PlatformPrincipal
    remote_models = {
        getattr(field.remote_field, "model", None) for field in model._meta.get_fields()
    }
    assert not {SchoolMembership, User} & remote_models

    provisioned = _provision()
    actor, platform = platform_actor(PROVISION)
    assert User.objects.filter(email=platform.email).count() == 0
    assert load_platform_permissions(platform) == frozenset()
    members, assignments = _tenant_counts(provisioned.school.id)
    assert (members, assignments) == (0, 0)
    with tenant_scope(provisioned.school.id):
        with pytest.raises(ForbiddenError):
            services.view_school_profile(actor, now=NOW)
        with pytest.raises(NotFoundError):
            services.verify_owner_invitation(actor, token=provisioned.token, now=NOW)


def test_the_planes_do_not_collapse_into_one_account(django_tx: None) -> None:
    """PRM-069: a shared address yields two independent accounts and neither resolution reads the
    other; a tenant principal cannot gain platform authority by carrying the codename."""
    shared = f"shared-{uuid4().hex[:8]}@example.com"
    user = make_user(shared)
    school = make_school(f"plane-{uuid4().hex[:8]}")
    membership = member(user, school.id)
    grant_role(membership, (CONFIGURE,), name="Tenant staff")
    platform = PlatformPrincipal.objects.create(email=shared, password_hash=UNUSABLE)

    assert load_platform_permissions(platform) == frozenset()
    assert not any(codename.startswith("platform.") for codename in permissions_for(membership))

    principal = Principal(
        user=user,
        platform_principal=None,
        membership=membership,
        tenant=TenantContext(school_id=school.id),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=NOW,
        permissions=frozenset({PROVISION, CONFIGURE}),
    )
    with pytest.raises(NotFoundError):
        services.provision_school_with_owner_invitation(
            principal,
            name="Tenant attempt",
            slug=f"tenant-attempt-{uuid4().hex[:8]}",
            recipient_email="someone@example.com",
            reason="tenant principal with a platform codename",
            now=NOW,
        )


# --------------------------------------------------------------------------------------------------
# PRM-077: activation-code redemption is authorization-neutral
# --------------------------------------------------------------------------------------------------


def test_activation_code_redemption_is_authorization_neutral(django_tx: None) -> None:
    """PRM-077: a redeemed code creates no membership, role assignment or platform standing."""
    school = make_school(f"code-{uuid4().hex[:8]}")
    plan = Plan.objects.create(
        name="Standard",
        code=f"std-{uuid4().hex[:8]}",
        unit_price_minor=100_000,
        currency="NGN",
        billing_period_days=365,
    )
    officer, _ = platform_actor(PROVISION)
    subscription = subscriptions.create_subscription(
        officer,
        school_id=school.id,
        plan_id=plan.id,
        licensed_quantity=1,
        requires_prepayment=False,
        now=NOW,
    )
    plaintext, _row = subscriptions.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    redeemer = make_user()
    before_members, before_assignments = _tenant_counts(school.id)
    before_platform = PlatformPrincipal.objects.count()

    result = subscriptions.redeem_activation_code(
        plaintext, now=NOW, redeemed_by_user_id=redeemer.id
    )

    after_members, after_assignments = _tenant_counts(school.id)
    assert (after_members, after_assignments) == (before_members, before_assignments) == (0, 0)
    assert PlatformPrincipal.objects.count() == before_platform
    assert result.school_id == school.id
    assert not hasattr(result, "permissions")

    with pytest.raises(NotFoundError):
        subscriptions.redeem_activation_code(plaintext, now=NOW)


# --------------------------------------------------------------------------------------------------
# Saving a school's identity: fresh step-up, tenant-bound, and not an onboarding completion
# --------------------------------------------------------------------------------------------------


def _owner(school: School) -> tuple[User, SchoolMembership, frozenset[str]]:
    user = make_user()
    membership = member(user, school.id)
    grant_role(membership, (CONFIGURE,), name="Owner")
    return user, membership, permissions_for(membership)


def test_saving_school_identity_needs_a_fresh_step_up_but_is_not_a_permission_denial(
    django_tx: None,
) -> None:
    """The Identity step is a held permission whose freshness window has lapsed, not a refusal.

    A denial and a missing confirmation are two different outcomes: the first is ``forbidden``, the
    second carries ``step_up_required`` so the wizard can offer the accepted step-up flow. Writing the
    identity is not completing onboarding, and it grants no authority.
    """
    school = make_school(f"identity-{uuid4().hex[:8]}", status=School.Status.ONBOARDING)
    user, membership, permissions = _owner(school)
    assignments_before = _tenant_counts(school.id)[1]

    with tenant_scope(school.id):
        with pytest.raises(StepUpRequiredError) as denied:
            services.configure_school(
                tenant_actor(user, school.id, permissions, membership=membership, step_up=None),
                now=NOW,
                name="Written without confirmation",
            )
        assert denied.value.code == "step_up_required"

        result = services.configure_school(
            tenant_actor(user, school.id, permissions, membership=membership),
            now=NOW,
            name="Identity saved",
        )

    assert result.name == "Identity saved"
    school.refresh_from_db()
    assert school.status == School.Status.ONBOARDING
    assert _tenant_counts(school.id)[1] == assignments_before


def test_a_school_principal_cannot_change_another_schools_identity(django_tx: None) -> None:
    """The bound tenant is authoritative; a School A owner with the codename cannot write School B, and
    the refusal is not-found so it does not disclose that School B exists."""
    home = make_school(f"home-{uuid4().hex[:8]}")
    other = make_school(f"other-{uuid4().hex[:8]}", status=School.Status.ONBOARDING)
    user, membership, permissions = _owner(home)

    with tenant_scope(other.id), pytest.raises(NotFoundError):
        services.configure_school(
            tenant_actor(user, other.id, permissions, membership=membership),
            now=NOW,
            name="Cross-tenant write",
        )

    other.refresh_from_db()
    assert other.name != "Cross-tenant write"
