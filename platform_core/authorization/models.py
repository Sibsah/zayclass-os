from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]


class Permission(models.Model):  # type: ignore[misc]
    class ScopeKind(models.TextChoices):  # type: ignore[misc]
        NONE = "none"
        CAMPUS = "campus"
        DEPARTMENT = "department"
        CLASS = "class"
        SUBJECT_OFFERING = "subject_offering"
        STUDENT = "student"
        CUSTOM = "custom"

    codename = models.CharField(max_length=128, primary_key=True)
    domain = models.CharField(max_length=64)
    scope_kind = models.CharField(max_length=32, choices=ScopeKind.choices, default=ScopeKind.NONE)
    is_sensitive = models.BooleanField(default=False)
    requires_step_up = models.BooleanField(default=False)
    # ADR-0024 section 1 condition 2: whether this codename may be conferred through ordinary role /
    # responsibility delegation. Default False, so possession alone never implies delegability.
    is_delegable = models.BooleanField(default=False)
    description = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "permission"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=~models.Q(codename__startswith="platform."),
                name="permission_excludes_platform_prefix",
            )
        ]


class Role(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(
        "tenancy.School", null=True, blank=True, on_delete=models.PROTECT, related_name="roles"
    )
    name = models.CharField(max_length=128)
    is_template = models.BooleanField(default=False)

    class Meta:
        db_table = "role"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="role_school_id_idx")
        ]


class RolePermission(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="role_permissions")
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "role_permission"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(fields=["role", "permission"], name="role_permission_uniq")
        ]


class RoleAssignment(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    membership = models.ForeignKey(
        "identity.SchoolMembership", on_delete=models.PROTECT, related_name="role_assignments"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    scope_ref = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "role_assignment"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["membership", "id"], name="role_assignment_membership_idx")
        ]


class PermissionGrant(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    membership = models.ForeignKey(
        "identity.SchoolMembership", on_delete=models.PROTECT, related_name="permission_grants"
    )
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name="+")
    scope_ref = models.UUIDField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "permission_grant"


class PlatformPermission(models.Model):  # type: ignore[misc]
    codename = models.CharField(max_length=128, primary_key=True)
    domain = models.CharField(max_length=64)
    is_sensitive = models.BooleanField(default=False)

    class Meta:
        db_table = "platform_permission"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=models.Q(codename__startswith="platform."),
                name="platform_permission_requires_prefix",
            )
        ]


class PlatformRole(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=128)
    is_template = models.BooleanField(default=False)

    class Meta:
        db_table = "platform_role"


class PlatformRolePermission(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_role = models.ForeignKey(
        PlatformRole, on_delete=models.PROTECT, related_name="role_permissions"
    )
    platform_permission = models.ForeignKey(
        PlatformPermission, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "platform_role_permission"


class PlatformRoleAssignment(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_principal = models.ForeignKey(
        "identity.PlatformPrincipal", on_delete=models.PROTECT, related_name="role_assignments"
    )
    platform_role = models.ForeignKey(
        PlatformRole, on_delete=models.PROTECT, related_name="assignments"
    )

    class Meta:
        db_table = "platform_role_assignment"
