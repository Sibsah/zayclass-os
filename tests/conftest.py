"""Foundation test bootstrap and the real-PostgreSQL harness for the isolation suite.

Lives as a file under tests/, not a subdirectory. The database fixtures below are used only by the
schema-backed tenancy and authorization suites; the rest of the foundation tests never open a
connection. They connect to the provisioned PostgreSQL instance as the runtime application role, so
row-level security is the role's real policy and not a mock, and every test rolls back what it writes.

The local-development credential is the placeholder recorded in `.env.example` and `compose.yaml`.
The secret scan recognises ``change_me`` by shape as a placeholder, so it is not a committed secret.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from uuid import UUID, uuid4

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
os.environ.setdefault("DJANGO_ENVIRONMENT", "test")
os.environ.setdefault("DJANGO_SECRET_KEY", "change_me")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "localhost,testserver")
os.environ.setdefault("POSTGRES_PASSWORD", "change_me")
os.environ.setdefault("POSTGRES_MIGRATE_PASSWORD", "change_me")

import django

django.setup()

import psycopg  # noqa: E402
import pytest  # noqa: E402
from django.conf import settings  # noqa: E402

TENANT_SETTING = "app.current_school_id"


def connection_kwargs(role: str | None = None) -> dict[str, object]:
    """Connection parameters for the runtime role, or the migration role when named."""
    config = settings.DATABASES["default"]
    options = config["OPTIONS"]
    user = role or config["USER"]
    password = config["PASSWORD"]
    if role == settings.DATABASE_ROLES["migrate"]:
        password = os.environ.get("POSTGRES_MIGRATE_PASSWORD") or password
    return {
        "host": config["HOST"],
        "port": config["PORT"],
        "dbname": config["NAME"],
        "user": user,
        "password": password,
        "connect_timeout": options["connect_timeout"],
    }


def open_connection(role: str | None = None) -> psycopg.Connection:
    connection = psycopg.connect(**connection_kwargs(role))
    connection.autocommit = False
    return connection


def set_tenant(cursor: psycopg.Cursor, school_id: UUID) -> None:
    cursor.execute("SELECT set_config(%s, %s, true)", [TENANT_SETTING, str(school_id)])


def clear_tenant(cursor: psycopg.Cursor) -> None:
    cursor.execute("SELECT set_config(%s, %s, true)", [TENANT_SETTING, ""])


@dataclass(frozen=True)
class TwoSchools:
    school_a: UUID
    school_b: UUID
    probe_a: UUID
    probe_b: UUID
    label_a: str
    label_b: str


def seed_two_schools(connection: psycopg.Connection) -> TwoSchools:
    """Insert School A and School B and one probe row owned by each.

    The probe rows are inserted while their own tenant is bound, which is the only way the
    ``WITH CHECK`` half of the policy admits them. ``school`` is deliberately unpoliced, so the two
    schools themselves need no context.
    """
    school_a, school_b = uuid4(), uuid4()
    probe_a, probe_b = uuid4(), uuid4()
    label_a, label_b = f"a-{uuid4()}", f"b-{uuid4()}"
    with connection.cursor() as cursor:
        for school_id, slug in ((school_a, "a"), (school_b, "b")):
            cursor.execute(
                "INSERT INTO school "
                "(id, name, slug, status, timezone, default_currency, custom_domain, "
                "official_email, official_phone, official_website, mission_statement, "
                "address_line_1, address_line_2, "
                "address_locality, address_region, address_postal_code, address_country_code) "
                "VALUES (%s, %s, %s, 'active', 'Africa/Lagos', 'NGN', '', "
                "'', '', '', '', '', '', '', '', '', '')",
                [school_id, f"School {slug.upper()}", f"rls-{slug}-{school_id}"],
            )
        set_tenant(cursor, school_a)
        cursor.execute(
            "INSERT INTO tenant_probe (id, school_id, label) VALUES (%s, %s, %s)",
            [probe_a, school_a, label_a],
        )
        set_tenant(cursor, school_b)
        cursor.execute(
            "INSERT INTO tenant_probe (id, school_id, label) VALUES (%s, %s, %s)",
            [probe_b, school_b, label_b],
        )
    return TwoSchools(school_a, school_b, probe_a, probe_b, label_a, label_b)


@pytest.fixture
def django_tx() -> Iterator[None]:
    """Run a test inside a Django transaction that is always rolled back.

    The authentication services persist sessions, reset tokens and recovery codes, and the
    single-use guarantees live in the database, so the security suite needs the real schema. This
    fixture gives those tests the runtime application role and the migration-built tables while
    leaving no row behind.
    """
    from django.db import transaction

    with transaction.atomic():
        yield
        transaction.set_rollback(True)


@pytest.fixture
def pg_connect() -> Callable[[str | None], psycopg.Connection]:
    """A factory for connections the test closes itself, for the pooled-reuse cases."""
    return open_connection


@pytest.fixture
def app_db() -> Iterator[psycopg.Connection]:
    connection = open_connection()
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def owner_db() -> Iterator[psycopg.Connection]:
    connection = open_connection(settings.DATABASE_ROLES["migrate"])
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def two_schools(app_db: psycopg.Connection) -> TwoSchools:
    return seed_two_schools(app_db)


@pytest.fixture
def committed_two_schools(app_db: psycopg.Connection) -> Iterator[TwoSchools]:
    """Seed School A and School B and commit, so a second connection can see them.

    Committed rows are the only way to prove a *reused pooled connection* does not carry a tenant
    between requests. Cleanup deletes each row under its own tenant, then the fixture rolls back.
    """
    seed = seed_two_schools(app_db)
    app_db.commit()
    try:
        yield seed
    finally:
        with app_db.cursor() as cursor:
            set_tenant(cursor, seed.school_a)
            cursor.execute("DELETE FROM tenant_probe WHERE label = %s", [seed.label_a])
            set_tenant(cursor, seed.school_b)
            cursor.execute("DELETE FROM tenant_probe WHERE label = %s", [seed.label_b])
        app_db.commit()


@pytest.fixture
def global_role_template(
    owner_db: psycopg.Connection, app_db: psycopg.Connection
) -> Iterator[UUID]:
    """A committed system-supplied tenant role template (``school_id IS NULL``, ADR-0016).

    Only a superuser creates templates in production; the migration role owns ``role`` and ``FORCE``
    makes the owner subject to the tenant policy, so this fixture lifts ``FORCE`` for the insert and
    restores it before committing. The runtime application role opens a second connection and must see
    exactly the committed template. Cleanup repeats the same sequence; ``app_db`` is rolled back first
    so its ``ACCESS SHARE`` locks cannot block the ``ALTER TABLE``.
    """
    role_id = uuid4()
    # Each step commits: an INSERT leaves pending foreign-key trigger events, and PostgreSQL refuses
    # an ALTER TABLE while they are pending, so the FORCE toggle cannot share a transaction with it.
    with owner_db.cursor() as cursor:
        cursor.execute("ALTER TABLE role NO FORCE ROW LEVEL SECURITY")
    owner_db.commit()
    with owner_db.cursor() as cursor:
        cursor.execute(
            "INSERT INTO role (id, school_id, name, is_template) VALUES (%s, NULL, %s, true)",
            [role_id, f"System Owner {role_id}"],
        )
    owner_db.commit()
    with owner_db.cursor() as cursor:
        cursor.execute("ALTER TABLE role FORCE ROW LEVEL SECURITY")
    owner_db.commit()
    try:
        yield role_id
    finally:
        app_db.rollback()
        with owner_db.cursor() as cursor:
            cursor.execute("ALTER TABLE role NO FORCE ROW LEVEL SECURITY")
        owner_db.commit()
        with owner_db.cursor() as cursor:
            cursor.execute("DELETE FROM role WHERE id = %s", [role_id])
        owner_db.commit()
        with owner_db.cursor() as cursor:
            cursor.execute("ALTER TABLE role FORCE ROW LEVEL SECURITY")
        owner_db.commit()
