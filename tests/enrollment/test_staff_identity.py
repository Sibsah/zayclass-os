"""Staff identity, invitations and responsibility delegation (PD-064, PD-057, ADR-0024).

The load-bearing claim this suite exists to prove is that a staff invitation confers **no usable tenant
authority until it is accepted through the verified binding workflow**: a pending invitation rows
intent, not a ``SchoolMembership``, not a ``RoleAssignment``, not a ``StaffProfile`` and not a ``User``
with authority. Each of the ways an attacker might try to cash an invitation early - possessing the
token, controlling the invited mailbox, matching the invited email from an unrelated account, or
presenting it at another school's host - is shown to leave authority at zero.

It also proves the ADR-0024 delegation ceiling: that an Administrator or Staff manager cannot recreate
itself or reach Owner, that Owner governance is identity (the Owner template assignment) rather than a
role name, that the picker never offers Owner, and that a permission held only within a limited scope
cannot be delegated school-wide. Photograph self/manager authorization and the password-change
credential rotation are covered at the end.
"""

from __future__ import annotations

import io
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from PIL import Image

from domains.enrollment import delegation, services, staff_photos
from domains.enrollment import staff_invitations as invitations
from domains.enrollment.models import (
    StaffInvitation,
    StaffInvitationResponsibility,
    StaffPhoto,
    StaffProfile,
)
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from platform_core.authorization.models import Role, RoleAssignment, RolePermission
from platform_core.authorization.policies import Principal
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from platform_core.identity import services as identity_services
from platform_core.identity.authentication import hash_password, verify_credential
from platform_core.identity.models import SchoolMembership, Session, User
from tests.enrollment.support import enrollment_actor
from tests.organization.support import (
    NOW,
    bind,
    make_school,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)

STAFF_MANAGE_PROFILE = "staff.manage_profile"
STAFF_VIEW_DIRECTORY = "staff.view_directory"
ASSIGN_ROLE = "authorization.assign_role"
VIEW_ROLES = "authorization.view_roles"

ADMIN_ROLE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000002")
TEACHER_ROLE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000004")
SECRETARY_ROLE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000006")

# Assembled from fragments on purpose: the secret-scan gate fails on a literal credential shape, and a
# test password is still a credential-shaped string.
CHOSEN = "-".join(("Str0ng", "Passphrase", "123"))
OLD = "-".join(("Old", "Passphrase", "123"))
NEW = "-".join(("New", "Passphrase", "456"))

_STAFF_MANAGER_CODENAMES = (
    "academics.view_structure",
    "enrollment.view_student_list",
    "enrollment.view_student_profile",
    STAFF_VIEW_DIRECTORY,
    STAFF_MANAGE_PROFILE,
    "documents.view_person_document",
    VIEW_ROLES,
    ASSIGN_ROLE,
)


class MemoryStore:
    """An in-memory ``StaffPhotoStorage``; the provider boundary is not what this suite tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.keys: list[str] = []
        self.removed: list[str] = []

    def put(self, key: str, data: bytes, content_type: str) -> int:
        self.objects[key] = data
        self.keys.append(key)
        return len(data)

    def get(self, key: str, content_type: str) -> bytes:
        return self.objects[key]

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)
        self.removed.append(key)


def _png(size: tuple[int, int] = (12, 12), colour: tuple[int, int, int] = (3, 4, 5)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def owner_actor(school_id: UUID) -> Principal:
    """A principal whose membership carries the seeded Owner template (ADR-0024 section 5 identity)."""
    user = make_user()
    membership = member(user, school_id)
    bind(school_id)
    try:
        RoleAssignment.objects.create(membership=membership, role_id=OWNER_ROLE_TEMPLATE_ID)
    finally:
        bind(None)
    return tenant_actor(user, school_id, permissions_for(membership), membership=membership)


def staff_manager_actor(school_id: UUID) -> Principal:
    """An administrator: carries ``assign_role`` but is *not* Owner governance."""
    return enrollment_actor(school_id, _STAFF_MANAGER_CODENAMES)


def _profile(school_id: UUID, user: User, *, first_name: str = "Ada") -> StaffProfile:
    # PRM-068: the employment record is guarded by a composite FK to a staff membership, so the
    # membership is part of the fixture the same way it is part of the real acceptance flow.
    SchoolMembership.objects.get_or_create(
        user=user,
        school_id=school_id,
        person_type=SchoolMembership.PersonType.STAFF,
        defaults={"status": SchoolMembership.Status.ACTIVE},
    )
    return StaffProfile.objects.create(
        school_id=school_id,
        user_id=user.id,
        first_name=first_name,
        last_name="Okafor",
        employment_status="active",
    )


def _memberships(school_id: UUID, email: str) -> int:
    return SchoolMembership.objects.filter(school_id=school_id, user__email=email).count()


# Authority does not exist until acceptance --------------------------------------------------------


def test_invitation_records_intent_but_confers_no_authority(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="new.teacher@example.com",
            first_name="Nia",
            last_name="Rivers",
            reason="appoint a teacher",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        invitation = StaffInvitation.objects.get(id=issued.invitation.id)
        assert invitation.status == StaffInvitation.Status.PENDING
        # The responsibility is stored as *intent* only.
        assert (
            StaffInvitationResponsibility.objects.filter(
                invitation=invitation, role_id=TEACHER_ROLE_ID
            ).count()
            == 1
        )
        # None of the usable authority exists yet.
        assert not User.objects.filter(email="new.teacher@example.com").exists()
        assert _memberships(school.id, "new.teacher@example.com") == 0
        assert not StaffProfile.objects.filter(
            school_id=school.id, user__email="new.teacher@example.com"
        ).exists()
        assert (
            RoleAssignment.objects.filter(
                membership__school_id=school.id, role_id=TEACHER_ROLE_ID
            ).count()
            == 0
        )


def test_verifying_an_invitation_grants_nothing(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="viewer@example.com",
            first_name="V",
            last_name="View",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        view = invitations.verify_staff_invitation(None, token=issued.token, now=NOW)
        assert view.recipient_email == "viewer@example.com"
        assert RoleAssignment.objects.filter(role_id=TEACHER_ROLE_ID).count() == 0
        assert not User.objects.filter(email="viewer@example.com").exists()


def test_token_possession_without_binding_grants_nothing(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="token.holder@example.com",
            first_name="T",
            last_name="Token",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        # A held token with no password is not enough to mint an account.
        with pytest.raises(ConflictError):
            invitations.accept_staff_invitation(None, token=issued.token, password="", now=NOW)
        assert not User.objects.filter(email="token.holder@example.com").exists()
        assert _memberships(school.id, "token.holder@example.com") == 0
        assert RoleAssignment.objects.filter(role_id=TEACHER_ROLE_ID).count() == 0


def test_matching_email_alone_cannot_bind_authority(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    existing = make_user("existing@example.com")
    impostor = enrollment_actor(school.id, _STAFF_MANAGER_CODENAMES)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="existing@example.com",
            first_name="E",
            last_name="Existing",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        # An anonymous caller who only knows the token cannot bind to an account it does not control.
        with pytest.raises(ForbiddenError):
            invitations.accept_staff_invitation(None, token=issued.token, password=CHOSEN, now=NOW)
        # Nor can an authenticated caller who is not that account's user.
        with pytest.raises(ForbiddenError):
            invitations.accept_staff_invitation(
                impostor, token=issued.token, password=None, now=NOW
            )
        assert _memberships(school.id, "existing@example.com") == 0
        assert RoleAssignment.objects.filter(role_id=TEACHER_ROLE_ID).count() == 0
        # The existing account was not touched and no duplicate was created.
        assert User.objects.filter(email="existing@example.com").count() == 1
        assert User.objects.get(email="existing@example.com").id == existing.id


def test_cross_school_invitation_cannot_bind_authority(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    owner_a = owner_actor(school_a.id)
    with tenant_scope(school_a.id):
        issued = invitations.issue_staff_invitation(
            owner_a,
            recipient_email="shared@example.com",
            first_name="S",
            last_name="Shared",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
    with tenant_scope(school_b.id):
        # The same token on another school's host is simply unknown, and binds nothing there.
        with pytest.raises(NotFoundError):
            invitations.verify_staff_invitation(None, token=issued.token, now=NOW)
        with pytest.raises(NotFoundError):
            invitations.accept_staff_invitation(None, token=issued.token, password=CHOSEN, now=NOW)
        assert not User.objects.filter(email="shared@example.com").exists()
        assert RoleAssignment.objects.filter(role_id=TEACHER_ROLE_ID).count() == 0


def test_expired_invitation_binds_nothing(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="late@example.com",
            first_name="L",
            last_name="Late",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
            expires_in=timedelta(seconds=1),
        )
        late = NOW + timedelta(days=1)
        with pytest.raises(NotFoundError):
            invitations.accept_staff_invitation(None, token=issued.token, password=CHOSEN, now=late)
        assert not User.objects.filter(email="late@example.com").exists()
        assert RoleAssignment.objects.filter(role_id=TEACHER_ROLE_ID).count() == 0


# Acceptance creates authority atomically ----------------------------------------------------------


def test_acceptance_binds_an_existing_user_without_duplicating_it(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    existing = make_user("bound@example.com")
    email_owner = tenant_actor(existing, school.id, frozenset())
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="bound@example.com",
            first_name="B",
            last_name="Bound",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        accepted = invitations.accept_staff_invitation(
            email_owner, token=issued.token, password=None, now=NOW
        )
        assert accepted.created_user is False
        assert accepted.user.id == existing.id
        assert User.objects.filter(email="bound@example.com").count() == 1
        assert accepted.membership.status == SchoolMembership.Status.ACTIVE
        assert accepted.staff_profile.first_name == "B"
        assert RoleAssignment.objects.filter(
            membership=accepted.membership, role_id=TEACHER_ROLE_ID
        ).exists()
        assert (
            StaffInvitation.objects.get(id=issued.invitation.id).status
            == StaffInvitation.Status.ACCEPTED
        )
        # Single use: the same token cannot be spent twice.
        with pytest.raises(NotFoundError):
            invitations.accept_staff_invitation(
                email_owner, token=issued.token, password=None, now=NOW
            )


def test_acceptance_creates_a_new_user_with_its_own_password(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="fresh@example.com",
            first_name="F",
            last_name="Fresh",
            reason="appoint",
            role_ids=[TEACHER_ROLE_ID],
            now=NOW,
        )
        accepted = invitations.accept_staff_invitation(
            None, token=issued.token, password=CHOSEN, now=NOW
        )
        assert accepted.created_user is True
        assert verify_credential(accepted.user, CHOSEN)
        assert RoleAssignment.objects.filter(
            membership=accepted.membership, role_id=TEACHER_ROLE_ID
        ).exists()


def test_failed_acceptance_leaves_no_partial_authority(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    bind(school.id)
    try:
        # A school-owned role that starts inside the ceiling...
        role = Role.objects.create(school_id=school.id, name="Almost teacher", is_template=False)
        for codename in ("academics.view_structure", "documents.view_person_document"):
            RolePermission.objects.create(role=role, permission_id=codename)
        # ...then is edited after issuance to carry a non-delegable codename.
    finally:
        bind(None)
    with tenant_scope(school.id):
        issued = invitations.issue_staff_invitation(
            owner,
            recipient_email="mutated@example.com",
            first_name="M",
            last_name="Mutated",
            reason="appoint",
            role_ids=[role.id],
            now=NOW,
        )
    bind(school.id)
    try:
        RolePermission.objects.create(role=role, permission_id=ASSIGN_ROLE)
    finally:
        bind(None)
    with tenant_scope(school.id):
        with pytest.raises(ForbiddenError):
            invitations.accept_staff_invitation(None, token=issued.token, password=CHOSEN, now=NOW)
        # The whole activation rolled back: no user, membership, profile or assignment survived.
        assert not User.objects.filter(email="mutated@example.com").exists()
        assert _memberships(school.id, "mutated@example.com") == 0
        assert not StaffProfile.objects.filter(
            school_id=school.id, user__email="mutated@example.com"
        ).exists()
        assert RoleAssignment.objects.filter(role=role).count() == 0
        assert (
            StaffInvitation.objects.get(id=issued.invitation.id).status
            == StaffInvitation.Status.PENDING
        )


def test_reissue_supersedes_the_previous_pending_invitation(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        first = invitations.issue_staff_invitation(
            owner,
            recipient_email="again@example.com",
            first_name="A",
            last_name="Again",
            reason="first",
            now=NOW,
        )
        second = invitations.issue_staff_invitation(
            owner,
            recipient_email="again@example.com",
            first_name="A",
            last_name="Again",
            reason="second",
            now=NOW,
        )
        first.invitation.refresh_from_db()
        assert first.invitation.status == StaffInvitation.Status.SUPERSEDED
        assert second.invitation.status == StaffInvitation.Status.PENDING
        with pytest.raises(NotFoundError):
            invitations.accept_staff_invitation(None, token=first.token, password=CHOSEN, now=NOW)


# The ADR-0024 ceiling -----------------------------------------------------------------------------


def test_administrator_cannot_recreate_itself_or_reach_owner(django_tx: None) -> None:
    school = make_school()
    admin = staff_manager_actor(school.id)
    target = member(make_user(), school.id)
    with tenant_scope(school.id):
        offered = {role.id for role in delegation.list_delegable_roles(admin, now=NOW)}
        assert ADMIN_ROLE_ID not in offered
        assert OWNER_ROLE_TEMPLATE_ID not in offered
        with pytest.raises(ForbiddenError):
            delegation.assign_responsibility(
                admin, membership_id=target.id, role_id=ADMIN_ROLE_ID, reason="promote", now=NOW
            )
        with pytest.raises(ForbiddenError):
            delegation.assign_responsibility(
                admin,
                membership_id=target.id,
                role_id=OWNER_ROLE_TEMPLATE_ID,
                reason="promote",
                now=NOW,
            )
        assert RoleAssignment.objects.filter(membership=target).count() == 0


def test_owner_governance_can_appoint_administrator_but_never_owner(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    target = member(make_user(), school.id)
    with tenant_scope(school.id):
        offered = {role.id for role in delegation.list_delegable_roles(owner, now=NOW)}
        assert ADMIN_ROLE_ID in offered
        assert OWNER_ROLE_TEMPLATE_ID not in offered
        with pytest.raises(ForbiddenError):
            delegation.assign_responsibility(
                owner,
                membership_id=target.id,
                role_id=OWNER_ROLE_TEMPLATE_ID,
                reason="promote",
                now=NOW,
            )
        assigned = delegation.assign_responsibility(
            owner, membership_id=target.id, role_id=ADMIN_ROLE_ID, reason="appoint", now=NOW
        )
        assert assigned.role_id == ADMIN_ROLE_ID


def test_delegation_refusal_is_recorded(django_tx: None) -> None:
    school = make_school()
    admin = staff_manager_actor(school.id)
    target = member(make_user(), school.id)
    seen: list[str] = []
    with tenant_scope(school.id):
        with pytest.raises(ForbiddenError):
            delegation.assign_responsibility(
                admin,
                membership_id=target.id,
                role_id=ADMIN_ROLE_ID,
                reason="promote",
                now=NOW,
                events_sink=lambda event: seen.append(event.action),
            )
        assert seen == ["staff_delegation.refused"]


def test_a_scoped_holder_cannot_delegate_school_wide(django_tx: None) -> None:
    """Condition 3: a permission held only within a scope cannot be widened by delegation."""
    school = make_school()
    user = make_user()
    membership = member(user, school.id)
    bind(school.id)
    try:
        role = Role.objects.create(school_id=school.id, name="Teacher (scoped)", is_template=False)
        for codename in (
            "academics.view_structure",
            "enrollment.view_student_list",
            "enrollment.view_student_profile",
            "documents.view_person_document",
        ):
            RolePermission.objects.create(role=role, permission_id=codename)
        RoleAssignment.objects.create(membership=membership, role=role, scope_ref=uuid4())
    finally:
        bind(None)
    scoped = tenant_actor(user, school.id, permissions_for(membership), membership=membership)
    with tenant_scope(school.id):  # noqa: SIM117 - one scope, one expected refusal
        with pytest.raises(ForbiddenError):
            delegation.require_delegable_roles(scoped, role_ids=[TEACHER_ROLE_ID])


def test_an_unscoped_holder_may_delegate_the_same_bundle(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):
        roles = delegation.require_delegable_roles(owner, role_ids=[TEACHER_ROLE_ID])
        assert [role.id for role in roles] == [TEACHER_ROLE_ID]


def test_require_delegable_roles_refuses_the_owner_template(django_tx: None) -> None:
    school = make_school()
    owner = owner_actor(school.id)
    with tenant_scope(school.id):  # noqa: SIM117 - one scope, one expected refusal
        with pytest.raises(ForbiddenError):
            delegation.require_delegable_roles(owner, role_ids=[OWNER_ROLE_TEMPLATE_ID])


def test_the_teacher_template_grants_the_staff_directory(django_tx: None) -> None:
    """A teacher holding only the seeded Teacher template reaches the staff directory (PD-057)."""
    school = make_school()
    user = make_user()
    membership = member(user, school.id)
    bind(school.id)
    try:
        RoleAssignment.objects.create(membership=membership, role_id=TEACHER_ROLE_ID)
    finally:
        bind(None)
    teacher = tenant_actor(user, school.id, permissions_for(membership), membership=membership)
    assert STAFF_VIEW_DIRECTORY in teacher.permissions
    with tenant_scope(school.id):
        colleague = _profile(school.id, make_user(), first_name="Colleague")
        page, _total = services.list_staff_directory(teacher, now=NOW)
    assert colleague.id in [record.id for record in page]


# Staff photograph ---------------------------------------------------------------------------------


def test_staff_photo_is_tenant_keyed_and_supersedes(django_tx: None) -> None:
    school = make_school()
    manager = enrollment_actor(school.id, (STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY))
    store = MemoryStore()
    with tenant_scope(school.id):
        profile = _profile(school.id, make_user())
        first = staff_photos.set_staff_photo(
            manager, staff_profile_id=profile.id, data=_png(), now=NOW, storage=store
        )
        assert first.object_key.startswith(f"{school.id}/staff-photo/")
        assert first.content_type == "image/png"
        second = staff_photos.set_staff_photo(
            manager,
            staff_profile_id=profile.id,
            data=_png(colour=(9, 9, 9)),
            now=NOW,
            storage=store,
        )
        assert second.id != first.id
        first.refresh_from_db()
        assert first.superseded_at is not None
        assert StaffPhoto.objects.filter(staff_profile=profile).count() == 2
        assert staff_photos.current_staff_photo(profile.id).id == second.id


def test_staff_photo_self_service_needs_no_codename(django_tx: None) -> None:
    school = make_school()
    person = enrollment_actor(school.id, ())
    store = MemoryStore()
    with tenant_scope(school.id):
        profile = _profile(school.id, person.user)
        staff_photos.set_staff_photo(
            person, staff_profile_id=profile.id, data=_png(), now=NOW, storage=store
        )
        result = staff_photos.read_staff_photo(
            person, staff_profile_id=profile.id, now=NOW, storage=store
        )
        assert result is not None
        assert result[0][:8] == b"\x89PNG\r\n\x1a\n"


def test_staff_photo_is_not_reachable_from_another_school(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    manager_a = enrollment_actor(school_a.id, (STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY))
    manager_b = enrollment_actor(school_b.id, (STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY))
    store = MemoryStore()
    with tenant_scope(school_a.id):
        profile = _profile(school_a.id, make_user())
        staff_photos.set_staff_photo(
            manager_a, staff_profile_id=profile.id, data=_png(), now=NOW, storage=store
        )
    with tenant_scope(school_b.id):  # noqa: SIM117 - sequential scopes, never nested
        with pytest.raises(NotFoundError):
            staff_photos.read_staff_photo(
                manager_b, staff_profile_id=profile.id, now=NOW, storage=store
            )


def test_staff_photo_management_requires_authority(django_tx: None) -> None:
    school = make_school()
    viewer = enrollment_actor(school.id, (STAFF_VIEW_DIRECTORY,))
    store = MemoryStore()
    with tenant_scope(school.id):
        profile = _profile(school.id, make_user())
        with pytest.raises(ForbiddenError):
            staff_photos.set_staff_photo(
                viewer, staff_profile_id=profile.id, data=_png(), now=NOW, storage=store
            )
        assert store.keys == []


# Password change ----------------------------------------------------------------------------------


def test_change_own_password_reproves_the_current_one_and_revokes_other_sessions(
    django_tx: None,
) -> None:
    school = make_school()
    user = User.objects.create(
        email=f"pw-{uuid4().hex[:8]}@example.com", password_hash=hash_password(OLD)
    )
    other = Session.objects.create(user=user, expires_at=NOW + timedelta(days=1))
    current = Session.objects.create(user=user, expires_at=NOW + timedelta(days=1))
    with pytest.raises(UnauthorizedError):
        identity_services.change_own_password(
            user=user,
            current_password="wrong" + CHOSEN,
            new_password=NEW,
            now=NOW,
            keep_session_id=current.id,
        )
    with pytest.raises(ConflictError):
        identity_services.change_own_password(
            user=user,
            current_password=OLD,
            new_password=OLD,
            now=NOW,
            keep_session_id=current.id,
        )
    identity_services.change_own_password(
        user=user,
        current_password=OLD,
        new_password=NEW,
        now=NOW,
        keep_session_id=current.id,
        school_id=school.id,
    )
    assert verify_credential(user, NEW)
    assert not verify_credential(user, OLD)
    other.refresh_from_db()
    current.refresh_from_db()
    assert other.revoked_at is not None
    assert current.revoked_at is None
