"""URL routes for the application shells and the PWA foundation.

These routes are not the product boundary; the API is. They render HTML frames only. Shell routes are
served without tenant binding because they do no tenant-scoped work: the authenticated context is
resolved by the API, where the tenant middleware and row-level security apply.
"""

from __future__ import annotations

from django.urls import path  # type: ignore[import-untyped]

from web import views

app_name = "web"

urlpatterns = [
    path("", views.home, name="home"),
    path("login", views.tenant_login, name="tenant-login"),
    path("claim/verify-email", views.tenant_claim_verify_email, name="tenant-claim-verify-email"),
    path("claim", views.tenant_claim, name="tenant-claim"),
    path(
        "claim/staff/verify-email",
        views.tenant_staff_claim_verify_email,
        name="tenant-staff-claim-verify-email",
    ),
    path("claim/staff", views.tenant_staff_claim, name="tenant-staff-claim"),
    path("app/", views.tenant_shell, name="tenant-shell"),
    path("app/account/", views.tenant_account, name="tenant-account"),
    path("app/academics/", views.tenant_academics, name="tenant-academics"),
    path(
        "app/academics/sessions/",
        views.tenant_academics,
        {"focus": "sessions"},
        name="tenant-academics-sessions",
    ),
    path(
        "app/academics/classes/",
        views.tenant_academics,
        {"focus": "classes"},
        name="tenant-academics-classes",
    ),
    path(
        "app/academics/subjects/",
        views.tenant_academics,
        {"focus": "subjects"},
        name="tenant-academics-subjects",
    ),
    path(
        "app/academics/departments/",
        views.tenant_academics,
        {"focus": "departments"},
        name="tenant-academics-departments",
    ),
    path(
        "app/academics/teaching-assignments/",
        views.tenant_academics,
        {"focus": "teaching-assignments"},
        name="tenant-academics-teaching-assignments",
    ),
    path("app/people/", views.tenant_people, name="tenant-people"),
    path(
        "app/people/students/",
        views.tenant_people,
        {"focus": "students"},
        name="tenant-people-students",
    ),
    path(
        "app/people/guardians/",
        views.tenant_people,
        {"focus": "guardians"},
        name="tenant-people-guardians",
    ),
    path(
        "app/people/staff/",
        views.tenant_people,
        {"focus": "staff"},
        name="tenant-people-staff",
    ),
    path("app/students/card/", views.tenant_student_card, name="tenant-student-card"),
    path("app/attendance/", views.tenant_attendance, name="tenant-attendance"),
    path("onboarding", views.tenant_onboarding, name="tenant-onboarding"),
    path("platform/login", views.platform_login, name="platform-login"),
    path("platform/", views.platform_shell, name="platform-shell"),
    path("manifest.webmanifest", views.web_manifest, name="web-manifest"),
    path("branding/logo", views.tenant_logo, name="tenant-logo"),
    path("service-worker.js", views.service_worker, name="service-worker"),
]
