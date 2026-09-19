"""Cross-tenant isolation for the organization domain's row-level-secured resources.

    TEN-001  - a user of School A receives nothing for a School B object, exercised per resource.
    TEN-002  - creating or mutating a row carrying another school's ``school_id`` fails.
    TEN-038  - a pending owner invitation is bound to exactly one school and cannot be resolved or
               activated for another.

These tests exercise row-level security alone, over a real PostgreSQL connection as the runtime
application role, so the database - not only the application scoping layer - is what refuses.
"""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest
from django.db import ProgrammingError, connection, transaction  # type: ignore[import-untyped]

from domains.organization import bootstrap, services
from domains.organization.models import (
    OwnerBootstrapSession,
    OwnerEmailVerification,
    OwnerInvitation,
    SchoolBrand,
)
from platform_core.common.errors import NotFoundError
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.tenancy.models import School
from tests.organization.support import (
    NOW,
    bind,
    make_school,
    make_user,
    member,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

TENANT_SETTING = "app.current_school_id"

PROVISION = "platform.provision_tenant"
CONFIGURE = "organization.configure_school"


def _set_app_tenant(conn: psycopg.Connection, school_id: object) -> None:
    with conn.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [TENANT_SETTING, str(school_id)])


def _seed_school(conn: psycopg.Connection, slug: str) -> object:
    school_id = uuid4()
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO school "
            "(id, name, slug, status, timezone, default_currency, custom_domain, official_email, "
            "official_phone, official_website, mission_statement, address_line_1, address_line_2, "
            "address_locality, address_region, address_postal_code, address_country_code) "
            "VALUES (%s, %s, %s, 'active', 'Africa/Lagos', 'NGN', '', "
            "'', '', '', '', '', '', '', '', '', '')",
            [school_id, f"School {slug}", f"{slug}-{school_id}"],
        )
    return school_id


def _seed_brand(conn: psycopg.Connection, school_id: object, colour: str) -> object:
    brand_id = uuid4()
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO school_brand "
            "(id, school_id, logo_key, motto, primary_colour, secondary_colour) "
            "VALUES (%s, %s, '', '', %s, '')",
            [brand_id, school_id, colour],
        )
    return brand_id


def _seed_campus(conn: psycopg.Connection, school_id: object, name: str) -> object:
    campus_id = uuid4()
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO campus (id, school_id, name, is_primary) VALUES (%s, %s, %s, false)",
            [campus_id, school_id, name],
        )
    return campus_id


def _seed_invitation(conn: psycopg.Connection, school_id: object, token_hash: str) -> object:
    invitation_id = uuid4()
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO owner_invitation "
            "(id, school_id, recipient_email, token_hash, status, created_at, expires_at, "
            "issued_by, issued_reason, revoked_reason) "
            "VALUES (%s, %s, 'owner@example.com', %s, 'pending', now(), now() + interval '7 days', "
            "%s, 'provisioning', '')",
            [invitation_id, school_id, token_hash, uuid4()],
        )
    return invitation_id


_COUNT_SQL = {
    "school_brand": "SELECT count(*) FROM school_brand WHERE id = %s",
    "campus": "SELECT count(*) FROM campus WHERE id = %s",
    "owner_invitation": "SELECT count(*) FROM owner_invitation WHERE id = %s",
}


def _count(conn: psycopg.Connection, table: str, row_id: object) -> int:
    with conn.cursor() as cursor:
        cursor.execute(_COUNT_SQL[table], [row_id])
        row = cursor.fetchone()
    assert row is not None
    return int(row[0])


def test_school_scoped_rows_are_invisible_to_another_tenant(app_db: psycopg.Connection) -> None:
    """TEN-001: School A receives nothing for School B's brand, campus or invitation."""
    school_a = _seed_school(app_db, "iso-a")
    school_b = _seed_school(app_db, "iso-b")
    brand_b = _seed_brand(app_db, school_b, "#112233")
    campus_b = _seed_campus(app_db, school_b, "B Campus")
    invitation_b = _seed_invitation(app_db, school_b, "b" * 64)

    _set_app_tenant(app_db, school_a)
    for table, row_id in (
        ("school_brand", brand_b),
        ("campus", campus_b),
        ("owner_invitation", invitation_b),
    ):
        assert _count(app_db, table, row_id) == 0, f"{table} leaked across tenants"

    _set_app_tenant(app_db, school_b)
    assert _count(app_db, "school_brand", brand_b) == 1
    assert _count(app_db, "campus", campus_b) == 1
    assert _count(app_db, "owner_invitation", invitation_b) == 1


def test_creating_a_row_for_another_school_is_refused(app_db: psycopg.Connection) -> None:
    """TEN-002: the WITH CHECK half refuses a brand carrying another school's id."""
    school_a = _seed_school(app_db, "write-a")
    school_b = _seed_school(app_db, "write-b")
    _set_app_tenant(app_db, school_a)
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        app_db.transaction(),
        app_db.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO school_brand "
            "(id, school_id, logo_key, motto, primary_colour, secondary_colour) "
            "VALUES (%s, %s, '', '', '', '')",
            [uuid4(), school_b],
        )


def test_mutating_another_schools_row_affects_nothing(app_db: psycopg.Connection) -> None:
    """TEN-002: the USING half hides School B's brand and campus from School A's writes."""
    school_a = _seed_school(app_db, "mut-a")
    school_b = _seed_school(app_db, "mut-b")
    brand_b = _seed_brand(app_db, school_b, "#445566")
    campus_b = _seed_campus(app_db, school_b, "Target Campus")

    _set_app_tenant(app_db, school_a)
    with app_db.cursor() as cursor:
        cursor.execute("UPDATE school_brand SET motto = 'taken over' WHERE id = %s", [brand_b])
        assert cursor.rowcount == 0
        cursor.execute("DELETE FROM school_brand WHERE id = %s", [brand_b])
        assert cursor.rowcount == 0
        cursor.execute("UPDATE campus SET name = 'taken over' WHERE id = %s", [campus_b])
        assert cursor.rowcount == 0
        cursor.execute("DELETE FROM campus WHERE id = %s", [campus_b])
        assert cursor.rowcount == 0

    _set_app_tenant(app_db, school_b)
    assert _count(app_db, "school_brand", brand_b) == 1
    assert _count(app_db, "campus", campus_b) == 1


def test_a_pending_invitation_is_not_resolvable_under_another_school(
    app_db: psycopg.Connection,
) -> None:
    """TEN-038: the same digest is invisible while a different school is bound."""
    school_a = _seed_school(app_db, "inv-a")
    school_b = _seed_school(app_db, "inv-b")
    digest = "d" * 64
    invitation_a = _seed_invitation(app_db, school_a, digest)

    _set_app_tenant(app_db, school_b)
    with app_db.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM owner_invitation WHERE token_hash = %s", [digest])
        row = cursor.fetchone()
        assert row is not None and int(row[0]) == 0

    _set_app_tenant(app_db, school_a)
    assert _count(app_db, "owner_invitation", invitation_a) == 1


def test_the_service_refuses_a_token_bound_to_another_school(django_tx: None) -> None:
    """TEN-038: an invitation issued for School A cannot be verified while School B is bound."""
    actor, _ = platform_actor(PROVISION)
    provisioned = services.provision_school_with_owner_invitation(
        actor,
        name="School A",
        slug=f"svc-a-{uuid4().hex[:8]}",
        recipient_email="owner@example.com",
        reason="provisioning",
        now=NOW,
    )
    other = make_school(f"svc-b-{uuid4().hex[:8]}")
    recipient = make_user("owner@example.com")
    principal = tenant_actor(recipient, other.id, frozenset())

    with tenant_scope(other.id), pytest.raises(NotFoundError) as failure:
        services.verify_owner_invitation(
            principal, token=provisioned.token, now=NOW, events_sink=None
        )
    assert str(failure.value) == "invitation is invalid"


def test_scoped_managers_confine_each_organization_resource(django_tx: None) -> None:
    """TEN-001/TEN-002: School A can neither read School B's SchoolBrand or OwnerInvitation through the
    scoped managers nor write a row carrying School B's id."""
    school_a = make_school(f"orm-a-{uuid4().hex[:8]}")
    actor, _ = platform_actor(PROVISION)
    provisioned = services.provision_school_with_owner_invitation(
        actor,
        name="School B",
        slug=f"orm-b-{uuid4().hex[:8]}",
        recipient_email="owner@example.com",
        reason="isolation",
        now=NOW,
    )
    school_b = provisioned.school
    invitation_b = provisioned.invitation
    with tenant_scope(school_b.id):
        brand_b = SchoolBrand.objects.create(school_id=school_b.id, primary_colour="#0a0b0c")

    limiter = InMemoryRateLimiter()
    keys = RateLimitKey("tenant")
    host = f"{school_b.slug}.example.com"
    opened = bootstrap.open_bootstrap(
        host=host,
        invitation_token=provisioned.token,
        now=NOW,
        limiter=limiter,
        keys=keys,
    )
    bootstrap.request_email_verification(
        host=host, bootstrap_token=opened.token, now=NOW, limiter=limiter, keys=keys
    )

    with tenant_scope(school_a.id):
        assert SchoolBrand.objects.filter(id=brand_b.id).count() == 0
        assert OwnerInvitation.objects.filter(id=invitation_b.id).count() == 0
        assert OwnerBootstrapSession.objects.filter(id=opened.bootstrap.id).count() == 0
        assert OwnerEmailVerification.objects.filter(bootstrap_id=opened.bootstrap.id).count() == 0
        with pytest.raises(ProgrammingError), transaction.atomic():
            OwnerInvitation.objects.create(
                school_id=school_b.id,
                recipient_email="intruder@example.com",
                token_hash="e" * 64,
                status="pending",
                created_at=NOW,
                expires_at=NOW,
                issued_by=uuid4(),
                issued_reason="cross-tenant",
            )
        with pytest.raises(ProgrammingError), transaction.atomic():
            OwnerBootstrapSession.objects.create(
                school_id=school_b.id,
                invitation=invitation_b,
                session_hash="f" * 64,
                created_at=NOW,
                expires_at=NOW,
            )
        with pytest.raises(ProgrammingError), transaction.atomic():
            OwnerEmailVerification.objects.create(
                school_id=school_b.id,
                bootstrap=opened.bootstrap,
                email="intruder@example.com",
                challenge_hash="a" * 64,
                created_at=NOW,
                expires_at=NOW,
            )

    with tenant_scope(school_b.id):
        assert SchoolBrand.objects.filter(id=brand_b.id).count() == 1
        assert OwnerInvitation.objects.filter(id=invitation_b.id).count() == 1
        assert OwnerBootstrapSession.objects.filter(id=opened.bootstrap.id).count() == 1
        assert OwnerEmailVerification.objects.filter(bootstrap_id=opened.bootstrap.id).count() == 1


def test_configuring_one_school_never_touches_another(django_tx: None) -> None:
    """TEN-001: a configure call writes the bound school only, leaving the other byte-identical."""
    school_a = make_school(f"cfg-a-{uuid4().hex[:8]}")
    school_b = make_school(f"cfg-b-{uuid4().hex[:8]}")
    before = School.objects.get(id=school_b.id).name
    user = make_user()
    membership = member(user, school_a.id)
    principal = tenant_actor(user, school_a.id, frozenset({CONFIGURE}), membership=membership)

    with tenant_scope(school_a.id):
        services.configure_school(principal, now=NOW, name="Renamed A")

    assert School.objects.get(id=school_a.id).name == "Renamed A"
    assert School.objects.get(id=school_b.id).name == before


def test_binding_helpers_clear_the_guc(django_tx: None) -> None:
    """The harness restores the unbound state so a later test cannot inherit a tenant."""
    school = make_school(f"harness-{uuid4().hex[:8]}")
    with tenant_scope(school.id), connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.current_school_id', true)")
        row = cursor.fetchone()
        assert row is not None and row[0] == str(school.id)
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.current_school_id', true)")
        row = cursor.fetchone()
        assert row is not None and (row[0] in (None, ""))
    bind(None)


# --------------------------------------------------------------------------------------------------
# ADR-0023 section 1: at most one pending owner invitation per school, enforced at the database layer
# --------------------------------------------------------------------------------------------------

_SCHOOL_INSERT = (
    "INSERT INTO school "
    "(id, name, slug, status, timezone, default_currency, custom_domain, official_email, "
    "official_phone, official_website, mission_statement, address_line_1, address_line_2, "
    "address_locality, address_region, address_postal_code, address_country_code) "
    "VALUES (%s, %s, %s, 'active', 'Africa/Lagos', 'NGN', '', '', '', '', '', '', '', '', '', '', '')"
)

_INVITATION_INSERT = (
    "INSERT INTO owner_invitation "
    "(id, school_id, recipient_email, token_hash, status, created_at, expires_at, "
    "issued_by, issued_reason, revoked_reason) "
    "VALUES (%s, %s, 'owner@example.com', %s, 'pending', now(), now() + interval '7 days', "
    "%s, 'provisioning', '')"
)


def _seed_committed_school(conn: psycopg.Connection, slug: str) -> object:
    school_id = uuid4()
    with conn.cursor() as cursor:
        cursor.execute(_SCHOOL_INSERT, [school_id, f"School {slug}", f"{slug}-{school_id}"])
    conn.commit()
    return school_id


def _insert_pending(conn: psycopg.Connection, school_id: object) -> str:
    digest = uuid4().hex + uuid4().hex
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute(_INVITATION_INSERT, [uuid4(), school_id, digest, uuid4()])
    return digest


def _delete_school(conn: psycopg.Connection, school_id: object) -> None:
    conn.rollback()
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM owner_invitation WHERE school_id = %s", [school_id])
    conn.commit()
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM school WHERE id = %s", [school_id])
    conn.commit()


def test_at_most_one_pending_invitation_per_school(app_db: psycopg.Connection, pg_connect) -> None:
    """TEN-038: a partial unique index, not the service lock alone, admits one pending invitation.

    A lock cannot serialize two issuances that both find no pending row to lock, so the invariant is
    carried by the database. Settled rows (superseded/revoked/accepted) stay, so history is preserved
    and only the live pending row is constrained.
    """
    school_id = _seed_committed_school(app_db, "one-pending")
    try:
        first_digest = _insert_pending(app_db, school_id)
        app_db.commit()

        contender = pg_connect()
        try:
            _set_app_tenant(contender, school_id)
            with pytest.raises(psycopg.errors.UniqueViolation), contender.cursor() as cursor:
                cursor.execute(
                    _INVITATION_INSERT,
                    [uuid4(), school_id, uuid4().hex + uuid4().hex, uuid4()],
                )
            contender.rollback()
        finally:
            contender.close()

        _set_app_tenant(app_db, school_id)
        with app_db.cursor() as cursor:
            cursor.execute(
                "UPDATE owner_invitation SET status = 'superseded', superseded_at = now() "
                "WHERE token_hash = %s",
                [first_digest],
            )
        app_db.commit()
        _insert_pending(app_db, school_id)
        app_db.commit()

        _set_app_tenant(app_db, school_id)
        with app_db.cursor() as cursor:
            cursor.execute(
                "SELECT status, count(*) FROM owner_invitation WHERE school_id = %s GROUP BY status",
                [school_id],
            )
            counts = dict(cursor.fetchall())
        assert counts == {"superseded": 1, "pending": 1}
    finally:
        _delete_school(app_db, school_id)


def test_a_competing_pending_insert_cannot_commit_beside_an_uncommitted_one(
    app_db: psycopg.Connection, pg_connect
) -> None:
    """TEN-038: a second concurrent pending insert blocks on the first and cannot both commit."""
    school_id = _seed_committed_school(app_db, "race-pending")
    try:
        _insert_pending(app_db, school_id)
        contender = pg_connect()
        try:
            _set_app_tenant(contender, school_id)
            with contender.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '500ms'")
            with pytest.raises(psycopg.errors.LockNotAvailable), contender.cursor() as cursor:
                cursor.execute(
                    _INVITATION_INSERT,
                    [uuid4(), school_id, uuid4().hex + uuid4().hex, uuid4()],
                )
        finally:
            contender.rollback()
            contender.close()
        app_db.rollback()
    finally:
        _delete_school(app_db, school_id)
