from __future__ import annotations

import uuid
from typing import Any, ClassVar, cast

from django.db import models  # type: ignore[import-untyped]
from django.db.models import Q  # type: ignore[import-untyped]

from platform_core.common.errors import TenantMismatchError, UnboundTenantError
from platform_core.tenancy.context import TENANT_COLUMN, current_tenant, require_tenant


class UnscopedQuerySet(models.QuerySet):  # type: ignore[misc]
    pass


class TenantQuerySet(models.QuerySet):  # type: ignore[misc]
    def _require_school_id(self) -> uuid.UUID:
        return require_tenant().school_id  # type: ignore[return-value]

    def _filter_tenant(self) -> TenantQuerySet:
        return cast(TenantQuerySet, self.filter(**{TENANT_COLUMN: self._require_school_id()}))


class TenantScopedManager(models.Manager):  # type: ignore[misc]
    def get_queryset(self) -> TenantQuerySet:
        context = current_tenant()
        if context is None or context.school_id is None or context.is_platform:
            raise UnboundTenantError("TenantScopedManager requires a bound tenant")
        return cast(
            TenantQuerySet,
            TenantQuerySet(self.model, using=self._db).filter(**{TENANT_COLUMN: context.school_id}),
        )


class UnscopedManager(models.Manager):  # type: ignore[misc]
    def get_queryset(self) -> UnscopedQuerySet:
        return UnscopedQuerySet(self.model, using=self._db)


class Organization(models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        SUSPENDED = "suspended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        db_table = "organization"


class School(models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):  # type: ignore[misc]
        PROVISIONED = "provisioned"
        ONBOARDING = "onboarding"
        ACTIVE = "active"
        PAST_DUE = "past_due"
        SUSPENDED = "suspended"
        CANCELLED = "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.PROTECT, related_name="schools"
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=80, unique=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PROVISIONED)
    timezone = models.CharField(max_length=64, default="Africa/Lagos")
    default_currency = models.CharField(max_length=3, default="NGN")
    custom_domain = models.CharField(max_length=255, blank=True, default="")
    # Institutional identity and official contact data (ERD.md section 1). These are the school's
    # contact fields, not a person's and not a credential: ``official_email`` is not a login identity
    # and ``official_phone`` is not an authentication factor. Optional components use the empty
    # string, matching ``custom_domain``, rather than a third null state.
    official_email = models.EmailField(blank=True, default="")
    official_phone = models.CharField(max_length=32, blank=True, default="")
    official_website = models.URLField(blank=True, default="")
    # The school's mission statement is institutional identity, so it lives on SCHOOL beside the
    # contact fields rather than with presentation branding (ERD.md section 1, PD-060). It is distinct
    # from ``SchoolBrand.motto``: either, both or neither may be supplied. Optional components use the
    # empty string, matching the contact fields, rather than a third null state.
    mission_statement = models.TextField(blank=True, default="")
    address_line_1 = models.CharField(max_length=255, blank=True, default="")
    address_line_2 = models.CharField(max_length=255, blank=True, default="")
    address_locality = models.CharField(max_length=128, blank=True, default="")
    address_region = models.CharField(max_length=128, blank=True, default="")
    address_postal_code = models.CharField(max_length=32, blank=True, default="")
    address_country_code = models.CharField(max_length=2, blank=True, default="")

    class Meta:
        db_table = "school"


class Campus(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="campuses")
    name = models.CharField(max_length=255)
    is_primary = models.BooleanField(default=False)

    objects = TenantScopedManager()
    all_tenants = UnscopedManager()

    class Meta:
        db_table = "campus"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(fields=["school", "name"], name="campus_school_name_uniq"),
            models.UniqueConstraint(
                fields=["school"],
                condition=Q(is_primary=True),
                name="campus_one_primary_per_school",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="campus_school_id_idx")
        ]


class TenantOwnedModel(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(School, on_delete=models.PROTECT)

    objects = TenantScopedManager()
    all_tenants = UnscopedManager()

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        context = require_tenant()
        school_id = getattr(self, TENANT_COLUMN, None)
        if school_id is None:
            setattr(self, TENANT_COLUMN, context.school_id)
            school_id = context.school_id
        if school_id != context.school_id:
            raise TenantMismatchError("row school_id does not match bound tenant")
        super().save(*args, **kwargs)


class TenantProbe(TenantOwnedModel):
    """Isolation probe used by TEN tests. Not a business entity."""

    label = models.CharField(max_length=64)

    class Meta:
        db_table = "tenant_probe"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "label"], name="tenant_probe_school_label_uniq"
            )
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="tenant_probe_school_id_idx")
        ]
