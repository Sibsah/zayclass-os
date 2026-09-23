"""Shared Django settings. Environment-specific modules import this module."""

from __future__ import annotations

import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.settings.env import (
    ConfigurationError,
    as_bool,
    as_list,
    build_redis_url,
    csv_hosts,
    environment_name,
    getenv,
    redis_auth_mode,
    require_secret,
)

BASE_DIR = Path(__file__).resolve().parents[2]
ENVIRONMENT = environment_name()

try:
    _k = require_secret("DJANGO_SECRET_KEY", environment=ENVIRONMENT)
except ConfigurationError as exc:
    raise ImproperlyConfigured(str(exc)) from exc
SECRET_KEY = _k

ALLOWED_HOSTS = as_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "config.apps.ConfigAppConfig",
    # Prompt 4 kernel. Tenancy, identity and authorization are wired because the tenant middleware
    # resolves against their models and the tenant plane needs the identity/membership tables. Audit,
    # events, notifications, branding, configuration and feature flags stay out until their own
    # prompts: an installed app is what makes its obligations applicable (APPLICABILITY.md section 4).
    "platform_core.tenancy.apps.TenancyConfig",
    "platform_core.identity.apps.IdentityConfig",
    "platform_core.authorization.apps.AuthorizationConfig",
    # Prompt 7 subscription billing. A control-plane app, not a business domain: it bills a whole
    # school and is administered by ZayClass operators (PD-049). Installing it makes the control_plane
    # capability present and `TEN-026` due, which is why its guard test lands in the same change.
    "control_plane.subscriptions.apps.SubscriptionsConfig",
    # Prompt 8A-I: the first business domain. Organization owns the school-facing identity, contact and
    # branding surface and the ADR-0023 initial-owner invitation bootstrap. Installing it makes the
    # `domains.organization` capability present, which is what activates the organization register rows
    # (TEN-038, PRM-067/069/075/076/077, SEC-065) and the business-schema integrity rows in the same
    # change that implements them.
    "domains.organization.apps.OrganizationConfig",
    # Prompt 9: the academic foundation and the minimum People/enrollment foundation it depends on.
    # `enrollment` is installed before `academics` so a reader sees the dependency direction, but the
    # migrations state it precisely: enrollment's session/class/arm/department references resolve to
    # academics, and academics' teacher assignment references enrollment's staff profile. Django breaks
    # that cycle by splitting the teacher-assignment tables into a later academics migration.
    "domains.enrollment.apps.EnrollmentConfig",
    "domains.academics.apps.AcademicsConfig",
    # Founder-directed daily student attendance and card-scanner slice. It depends on enrollment
    # (student, enrollment, card) so it is installed after it. Installing it makes the
    # `domains.attendance` capability present, which is what activates its register rows
    # (TEN, PRM, INT-023) in the same change that implements them.
    "domains.attendance.apps.AttendanceConfig",
]

MIDDLEWARE = [
    # Outermost: converts kernel tenant errors raised by TenantMiddleware into the API envelope and
    # guarantees the tenant/RLS context is cleared on the failure path. Kernel code cannot import this
    # composition root (ARC-001 R7), so the mapping lives here and the binding lives in platform_core.
    "config.tenancy.TenantErrorMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.RequestIdMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    # django-ninja exempts its views from the middleware check, so the API planes need their own
    # explicit CSRF enforcement for cookie-authenticated browser requests (bearer clients are exempt).
    "config.middleware.BrowserCsrfMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
    "config.logging.BoundLogContextMiddleware",
    "platform_core.identity.middleware.AuthenticationMiddleware",
    "config.tenancy.BoundTenantMiddleware",
    "config.middleware.ApiErrorEnvelopeMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Application shells live in the presentation layer, which is not an installed app, so their
        # templates are named here rather than discovered through APP_DIRS.
        "DIRS": [BASE_DIR / "web" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

# PostgreSQL is the only supported engine. SQLite is not a production or test stand-in.
_DB_SSLMODE = getenv("POSTGRES_SSLMODE", "prefer") or "prefer"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": getenv("POSTGRES_DB", "zayclass"),
        "USER": getenv("POSTGRES_USER", "zayclass_app"),
        "PASSWORD": getenv("POSTGRES_PASSWORD", ""),
        "HOST": getenv("POSTGRES_HOST", "127.0.0.1"),
        "PORT": getenv("POSTGRES_PORT", "5432"),
        "OPTIONS": {
            "sslmode": _DB_SSLMODE,
            "connect_timeout": 5,
        },
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": False,
    }
}

# The application role is deployment configuration and, crucially, is *not* the role a process
# connects as: migrations connect as the migration role while granting DML to the application role, so
# `POSTGRES_APP_USER` is read independently of `POSTGRES_USER`. Deriving it from `POSTGRES_USER` would
# make a migration that runs with `POSTGRES_USER=zayclass_migrate` grant to itself and leave the
# runtime role without privileges, which is exactly the non-reproducible privilege set `G-01.13`
# forbids.
DATABASE_ROLES = {
    "app": getenv("POSTGRES_APP_USER", "zayclass_app"),
    "migrate": getenv("POSTGRES_MIGRATE_USER", "zayclass_migrate"),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
LOCALE_PATHS = [BASE_DIR / "locale"]

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Presentation assets authored for the application shells. The built JavaScript bundle is generated by
# the Vite build in `frontend/` into `web/static/web/dist/`; CSS and icons are hand-authored and need no
# build step, so the shells remain styled even before the bundle is built.
STATICFILES_DIRS = [BASE_DIR / "web" / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# The platform brand layer (PRODUCT IDENTITY). One dict is the single source of the product name, so no
# template or service hard-codes it and a rename is a configuration change (PRODUCT NAMING RULE,
# ARC-009). School branding is tenant data and is not configured here.
PLATFORM_BRAND = {
    "product_name": "ZayClass OS",
    "short_name": "ZayClass",
    "tagline": "The Operating System for Education",
    "legal_company_name": "",
    "support_email": "",
    "support_phone": "",
    "primary_domain": "",
    "documentation_url": "",
    "privacy_policy_url": "",
    "terms_url": "",
    "theme_colour": "#0f766e",
}

SESSION_COOKIE_NAME = "sessionid"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = as_list("DJANGO_CSRF_TRUSTED_ORIGINS")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

REDIS_HOST = getenv("REDIS_HOST", "127.0.0.1") or "127.0.0.1"
REDIS_PORT = int(getenv("REDIS_PORT", "6379") or "6379")
REDIS_DB = int(getenv("REDIS_DB", "0") or "0")
REDIS_PASSWORD = getenv("REDIS_PASSWORD", "") or ""
REDIS_KEY_PREFIX = getenv("REDIS_KEY_PREFIX", "app") or "app"
REDIS_USE_TLS = as_bool("REDIS_USE_TLS", False)
try:
    REDIS_AUTH_MODE = redis_auth_mode(ENVIRONMENT)
    _constructed_redis = build_redis_url(
        host=REDIS_HOST,
        port=REDIS_PORT,
        db=REDIS_DB,
        use_tls=REDIS_USE_TLS,
        auth_mode=REDIS_AUTH_MODE,
        environment=ENVIRONMENT,
        **{"password": REDIS_PASSWORD},
    )
except ConfigurationError as exc:
    raise ImproperlyConfigured(str(exc)) from exc
if ENVIRONMENT in {"production", "staging"}:
    REDIS_URL = _constructed_redis
else:
    REDIS_URL = getenv("REDIS_URL", _constructed_redis) or _constructed_redis

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": REDIS_KEY_PREFIX,
        "TIMEOUT": 300,
    }
}

CELERY_BROKER_URL = getenv("CELERY_BROKER_URL", REDIS_URL) or REDIS_URL
CELERY_RESULT_BACKEND = getenv("CELERY_RESULT_BACKEND", REDIS_URL) or REDIS_URL
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_DEFAULT_QUEUE = "general"
CELERY_TASK_QUEUES = (
    "security",
    "critical",
    "notifications",
    "general",
    "documents",
    "reports",
    "maintenance",
)
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600}

STORAGE_BACKEND = getenv("STORAGE_BACKEND", "local") or "local"
STORAGE_LOCAL_ROOT = Path(getenv("STORAGE_LOCAL_ROOT", str(BASE_DIR / "var" / "storage")) or "")
STORAGE_SIGNING_TTL_SECONDS = int(getenv("STORAGE_SIGNING_TTL_SECONDS", "120") or "120")

# School-logo intake bounds (ADR-0022 SC-1). A logo is decoded and re-encoded before it is stored, so
# these limits bound the work a crafted upload can ask the server to do as well as the stored object.
SCHOOL_LOGO_MAX_BYTES = int(getenv("SCHOOL_LOGO_MAX_BYTES", str(2 * 1024 * 1024)) or "")
SCHOOL_LOGO_MAX_DIMENSION = int(getenv("SCHOOL_LOGO_MAX_DIMENSION", "1024") or "1024")
SCHOOL_LOGO_MAX_PIXELS = int(getenv("SCHOOL_LOGO_MAX_PIXELS", "1048576") or "1048576")
SECURE_PROXY_SSL_HEADER: tuple[str, str] | None = None

HEALTH_POSTGRES_TIMEOUT_SECONDS = 2.0
HEALTH_REDIS_TIMEOUT_SECONDS = 1.0

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_context": {"()": "config.logging.RequestContextFilter"},
        "redact": {"()": "config.logging.RedactingFilter"},
    },
    "formatters": {
        "json": {"()": "config.logging.JsonFormatter"},
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": sys.stdout,
            "filters": ["request_context", "redact"],
            "formatter": "json",
        }
    },
    "root": {"handlers": ["stdout"], "level": getenv("LOG_LEVEL", "INFO") or "INFO"},
    "loggers": {
        "django.security": {"handlers": ["stdout"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["stdout"], "level": "WARNING", "propagate": False},
    },
}

SILENCED_SYSTEM_CHECKS: list[str] = []

# Routes on the tenant plane that may be served without a bound tenant. The tenant middleware treats
# every other resolved route as tenant-required, so adding a route cannot silently make it optional;
# opting out is the explicit act of listing its view name here. See platform_core/tenancy/middleware.py
# and ADR-0003. Metadata, login and the pre-membership journeys (owner bootstrap ADR-0025; staff
# invitation claim PD-064) are the only public surface.
TENANT_OPTIONAL_ROUTE_NAMES = frozenset(
    {
        "tenant_api_v1:tenant_meta",
        "tenant_api_v1:auth_login",
        "tenant_api_v1:owner_bootstrap_open",
        "tenant_api_v1:owner_bootstrap_status",
        "tenant_api_v1:owner_bootstrap_email_challenge",
        "tenant_api_v1:owner_bootstrap_verify_email",
        "tenant_api_v1:owner_bootstrap_authenticate",
        "tenant_api_v1:owner_bootstrap_mfa",
        "tenant_api_v1:owner_bootstrap_account",
        "tenant_api_v1:owner_bootstrap_account_mfa",
        "tenant_api_v1:owner_bootstrap_accept",
        "tenant_api_v1:verify_staff_invitation",
        "tenant_api_v1:accept_staff_invitation",
        "tenant_api_v1:staff_claim_open",
        "tenant_api_v1:staff_claim_status",
        "tenant_api_v1:staff_claim_email_challenge",
        "tenant_api_v1:staff_claim_verify_email",
        "tenant_api_v1:staff_claim_authenticate",
        "tenant_api_v1:staff_claim_mfa",
        "tenant_api_v1:staff_claim_account",
        "tenant_api_v1:staff_claim_account_mfa",
        "tenant_api_v1:staff_claim_accept",
    }
)

# Separate session cookies per plane, so a tenant session and a platform session cannot be presented
# on the other plane's endpoints (04-AUTHENTICATION.md section 8: the control plane has a separate URL
# namespace and a separate session cookie).
AUTH_SESSION_COOKIE = "zayclass_session"
AUTH_PLATFORM_SESSION_COOKIE = "zayclass_platform_session"
# The pre-membership owner bootstrap carries its own cookie (ADR-0025 section 5). It is not the tenant
# session and not the platform session; a bootstrap credential is refused by both planes.
AUTH_OWNER_BOOTSTRAP_COOKIE = "zayclass_owner_bootstrap"
# The pre-membership staff claim carries its own cookie (PD-064), separate from the owner bootstrap so a
# claim credential and a bootstrap credential cannot be presented to the other flow.
AUTH_STAFF_CLAIM_COOKIE = "zayclass_staff_claim"

# Absolute origin used to build the invitation and email-challenge links. Empty falls back to the
# request host, which is correct for development; a deployment sets the canonical origin.
PUBLIC_BASE_URL = getenv("PUBLIC_BASE_URL", "") or ""

# Outbound email. The default is the console backend so a developer reads messages on stdout and no
# laptop accidentally mails real people. A deployment sets EMAIL_BACKEND to the SMTP backend and
# supplies credentials; production refuses the console/locmem backend so a security notification can
# never be reported as submitted when nothing left the machine (ADR-0020, DeliveryState.SUBMITTED).
EMAIL_BACKEND = getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = getenv("EMAIL_HOST", "")
EMAIL_PORT = int(getenv("EMAIL_PORT", "587") or "587")
EMAIL_HOST_USER = getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = as_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = as_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(getenv("EMAIL_TIMEOUT", "10") or "10")
# The from-address is a deliverable mailbox the operator controls, not a secret. The placeholder is
# deliberately unroutable so production must set a real one (see production.py).
DEFAULT_FROM_EMAIL = getenv("DEFAULT_FROM_EMAIL", "no-reply@localhost")

# Security email through Resend. A configured RESEND_API_KEY selects the Resend adapter in the
# composition root instead of the Django email backend (config/ports/email.py); it is a secret and is
# never logged. RESEND_FROM_EMAIL must be a sender on a domain verified at Resend, and falls back to
# DEFAULT_FROM_EMAIL when unset.
RESEND_API_KEY = getenv("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = getenv("RESEND_FROM_EMAIL", "")
RESEND_API_URL = getenv("RESEND_API_URL", "https://api.resend.com/emails")
RESEND_TIMEOUT = int(getenv("RESEND_TIMEOUT", "10") or "10")

if ENVIRONMENT == "production":
    try:
        ALLOWED_HOSTS = csv_hosts("DJANGO_ALLOWED_HOSTS", required=True)
    except ConfigurationError as exc:
        raise ImproperlyConfigured(str(exc)) from exc
