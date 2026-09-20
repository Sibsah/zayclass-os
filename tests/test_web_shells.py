"""The server-rendered shells: asset wiring, interaction hooks and the plane each declares.

These tests are database-free on purpose. They drive the views through a request factory and replace
the host-to-school lookup, so they open no connection and belong with the foundation tests rather than
the real-PostgreSQL isolation suite. What they hold is the contract the stylesheet and the progressive
module depend on - the asset links, the ``data-*`` hooks, the bootstrap script and the per-origin
manifest - which nothing else in the suite reads.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from uuid import uuid4

from django.test import Client, RequestFactory, override_settings

from domains.organization.logo import PublicSchoolBrand
from web import views

_BOOTSTRAP = re.compile(r'<script id="zc-bootstrap" type="application/json">(.*?)</script>', re.S)


def _render(view: object) -> str:
    request = RequestFactory().get("/")
    with mock.patch.object(views, "public_branding_for_host", return_value=None):
        response = view(request)
    return response.content.decode()


def _bootstrap(view: object) -> dict:
    match = _BOOTSTRAP.search(_render(view))
    assert match is not None, "the shell always emits the bootstrap payload"
    return json.loads(match.group(1))


def test_home_wires_the_assets_and_the_bootstrap_payload() -> None:
    body = _render(views.home)
    assert "static/web/css/app.css" in body
    assert "static/web/js/main.js" in body
    assert 'id="zc-bootstrap"' in body
    assert 'class="zc-skip-link"' in body
    assert 'name="viewport"' in body
    assert 'href="/manifest.webmanifest"' in body


def test_tenant_login_renders_labelled_controls_and_a_submit_hook() -> None:
    body = _render(views.tenant_login)
    assert "data-login-form" in body
    assert 'for="zc-email"' in body
    assert 'id="zc-email"' in body
    assert 'autocomplete="current-password"' in body
    assert "data-login-submit" in body
    assert 'id="zc-auth-error"' in body


def test_tenant_shell_declares_the_tenant_plane_and_hooks() -> None:
    body = _render(views.tenant_shell)
    assert 'data-shell="tenant"' in body
    assert "data-user-menu" in body
    assert "data-user-menu-trigger" in body
    assert "data-user-menu-panel" in body
    assert "data-logout" in body
    assert "data-nav" in body
    assert "data-nav-toggle" in body
    assert "data-nav-scrim" in body
    assert 'id="zc-main"' in body
    assert '"loginPath": "/login"' in body


def test_account_and_security_shell_carries_the_diagnostics() -> None:
    """The sessions, two-factor and capability surfaces live on the account page, not the dashboard."""
    body = _render(views.tenant_account)
    assert 'data-page="tenant-account"' in body
    assert "data-permission-list" in body
    assert "data-session-list" in body
    assert "data-security-card" in body
    payload = _bootstrap(views.tenant_account)
    assert payload["sessionsUrl"] == "/api/v1/auth/sessions"
    assert payload["stepUpUrl"] == "/api/v1/auth/step-up"


def test_account_page_keeps_raw_capabilities_behind_a_collapsed_disclosure() -> None:
    """The permission list is diagnostic, not navigation: it sits in a closed ``details`` labelled as
    effective permissions, alongside the real controls a person comes for (identity, sign out)."""
    body = _render(views.tenant_account)
    details = body[body.index("<details") : body.index("</details>") + len("</details>")]
    assert "Effective permissions" in details
    assert "data-permission-list" in details
    # The codenames are data for a client-side list, never rendered as links or buttons by the shell.
    assert "<a " not in details
    assert "<button" not in details
    assert "data-account-email" in body
    assert "data-logout" in body
    # The Advanced section is a disclosure, not the primary content, so it opens closed.
    assert "<details" in body and "<details open" not in body


def test_the_academics_shell_declares_the_structure_hooks() -> None:
    """The configuration screen reserves the hooks the progressive module fills from the API."""
    body = _render(views.tenant_academics)
    payload = _bootstrap(views.tenant_academics)
    assert 'data-page="tenant-academics"' in body
    assert 'data-shell="tenant"' in body
    assert "data-academics" in body
    assert 'aria-labelledby="zc-academics-heading"' in body
    assert "data-academics-loading" in body
    assert "data-academics-body" in body
    assert 'id="zc-academics-alert"' in body
    assert payload["plane"] == "tenant"
    assert payload["meUrl"] == "/api/v1/auth/me"
    assert payload["loginPath"] == "/login"
    assert "secret" not in payload


def test_platform_shell_is_marked_as_the_control_plane() -> None:
    body = _render(views.platform_shell)
    assert 'data-shell="platform"' in body
    assert "zc-shell--platform" in body
    assert 'data-page="platform-shell"' in body
    assert "/platform-api/v1/auth/me" in body


def test_the_shells_expose_the_two_factor_lifecycle_hooks() -> None:
    """The account and control-plane shells carry the controls wired to the MFA endpoints."""
    tenant = _render(views.tenant_account)
    platform = _render(views.platform_shell)
    for body in (tenant, platform):
        assert "data-security-card" in body
        assert "data-step-up-submit" in body
        assert "data-mfa-enroll" in body
        assert "data-mfa-verify" in body
        assert "data-mfa-recovery" in body
        assert "data-mfa-remove" in body


def test_the_shell_bootstrap_names_the_mfa_endpoints_but_carries_no_secret() -> None:
    """URLs are safe to embed in the page; the provisioning secret is never part of the bootstrap."""
    payload = _bootstrap(views.tenant_shell)
    assert payload["stepUpUrl"] == "/api/v1/auth/step-up"
    assert payload["mfaEnrollUrl"] == "/api/v1/auth/mfa/enroll"
    assert payload["mfaVerifyUrl"] == "/api/v1/auth/mfa/enroll/verify"
    assert payload["mfaRecoveryUrl"] == "/api/v1/auth/mfa/recovery-codes"
    assert payload["mfaDisableUrl"] == "/api/v1/auth/mfa/disable"
    assert "secret" not in payload


def test_focused_workspaces_mark_the_section_and_its_title() -> None:
    """A focused route renders one section: the marker the client reads and a matching heading."""
    for focus, title in (
        ("students", "Students"),
        ("guardians", "Parents and guardians"),
        ("staff", "Staff"),
    ):
        body = _render_focus(views.tenant_people, focus)
        assert f'data-people-focus="{focus}"' in body, focus
        assert title in body, focus
    for focus, title in (
        ("sessions", "Sessions &amp; terms"),
        ("classes", "Classes &amp; arms"),
        ("subjects", "Subjects"),
        ("departments", "Departments"),
        ("teaching-assignments", "Teaching assignments"),
    ):
        body = _render_focus(views.tenant_academics, focus)
        assert f'data-academics-focus="{focus}"' in body, focus
        assert title in body, focus


def test_a_focused_workspace_hides_the_section_switcher() -> None:
    """A focused page has nothing to switch between, so it does not offer the other sections' tabs."""
    focused = _render_focus(views.tenant_people, "students")
    assert "data-people-tabs" not in focused
    unfiltered = _render(views.tenant_people)
    assert "data-people-tabs" in unfiltered


def test_an_unknown_focus_falls_back_to_the_unfiltered_workspace() -> None:
    """An unrecognised focus is not a route to an invented section; it renders the whole workspace."""
    body = _render_focus(views.tenant_people, "made-up")
    assert 'data-people-focus=""' in body


def _render_focus(view: object, focus: str) -> str:
    request = RequestFactory().get("/")
    with mock.patch.object(views, "public_branding_for_host", return_value=None):
        response = view(request, focus=focus)
    return response.content.decode()


def test_the_onboarding_shell_names_the_organization_endpoints_and_steps() -> None:
    body = _render(views.tenant_onboarding)
    payload = _bootstrap(views.tenant_onboarding)
    assert payload["activationUrl"] == "/api/v1/organization/activation"
    assert payload["profileUrl"] == "/api/v1/organization/profile"
    assert payload["brandingUrl"] == "/api/v1/organization/branding"
    assert payload["onboardingCompleteUrl"] == "/api/v1/organization/onboarding/complete"
    assert payload["academicsOverviewUrl"] == "/api/v1/academics/overview"
    assert payload["academicsSessionsUrl"] == "/api/v1/academics/sessions"
    assert payload["academicsTermsUrl"] == "/api/v1/academics/terms"
    assert payload["academicsClassesUrl"] == "/api/v1/academics/classes"
    assert payload["academicsSubjectsUrl"] == "/api/v1/academics/subjects"
    assert payload["stepUpUrl"] == "/api/v1/auth/step-up"
    assert payload["loginPath"] == "/login"
    assert "data-onboarding" in body
    assert "data-stepup-panel" in body
    assert 'id="zc-stepup-code"' in body
    assert "data-stepup-submit" in body
    assert "data-stepup-cancel" in body
    for step in ("activate", "identity", "appearance", "academics", "review", "finish"):
        assert f'data-step="{step}"' in body
        assert f'data-step-indicator="{step}"' in body


def test_the_student_card_shell_declares_the_identity_hooks() -> None:
    """The ID-card workspace reserves the hooks the progressive module fills from the identity API."""
    body = _render(views.tenant_student_card)
    payload = _bootstrap(views.tenant_student_card)
    assert 'data-page="tenant-student-card"' in body
    assert 'data-shell="tenant"' in body
    assert "data-student-card" in body
    assert "data-student-card-host" in body
    assert "data-card-photo-note" in body
    assert 'href="/app/people/students/"' in body
    assert "data-card-issue" in body
    assert "data-card-reissue" in body
    assert "data-card-revoke" in body
    assert "data-card-print" in body
    assert "data-card-photo-input" not in body
    assert payload["studentIdentityUrl"] == "/api/v1/enrollment"
    assert payload["studentCardPath"] == "/app/students/card/"
    assert "secret" not in payload


def test_the_shell_bootstrap_names_the_dashboard_endpoint() -> None:
    payload = _bootstrap(views.tenant_shell)
    assert payload["dashboardUrl"] == "/api/v1/organization/dashboard"


def test_the_signed_in_shells_can_route_a_non_active_school_to_onboarding() -> None:
    """Both sign-in and the workspace tell the client where an unfinished school belongs.

    The lifecycle decision is the server's activation read; the page only names the endpoints and the
    onboarding path, so routing stays server-authoritative and no lifecycle state is embedded here.
    """
    for view in (views.tenant_login, views.tenant_shell):
        payload = _bootstrap(view)
        assert payload["activationUrl"] == "/api/v1/organization/activation"
        assert payload["onboardingPath"] == "/onboarding"
        assert payload["shellPath"] == "/app/"


def test_the_onboarding_shell_never_exposes_internal_identity_or_the_slug() -> None:
    """The wizard carries the school's names only. It has no slug, school id or tenant id input."""
    body = _render(views.tenant_onboarding)
    document = _document(views.tenant_onboarding)
    names = {control.get("name") for control in document.controls}
    assert "slug" not in names
    assert "school_id" not in names
    assert "tenant_id" not in names
    assert "data-tenant" not in body
    # The activation field opts out of autofill so the browser never offers the code back.
    assert re.search(r'id="zc-activation-code"[^>]*autocomplete="off"', body, re.S)


def test_manifest_is_per_origin_json_with_private_icons() -> None:
    request = RequestFactory().get("/manifest.webmanifest")
    with mock.patch.object(views, "public_branding_for_host", return_value=None):
        response = views.web_manifest(request)
    assert response["Content-Type"].startswith("application/manifest+json")
    manifest = json.loads(response.content)
    assert manifest["start_url"] == "/app/"
    assert manifest["display"] == "standalone"
    assert manifest["icons"]
    assert all(icon["src"].endswith(".svg") for icon in manifest["icons"])
    # A PWA install is per-origin, so a shared cache must key the manifest on the host.
    assert response["Vary"] == "Host"
    assert "public" in response["Cache-Control"] and "max-age" in response["Cache-Control"]


def test_manifest_prefers_the_schools_own_logo_and_theme() -> None:
    school = PublicSchoolBrand(
        school_id=uuid4(),
        school_name="School B",
        slug="b",
        motto="",
        primary_colour="#123456",
        secondary_colour="",
        has_logo=True,
    )
    request = RequestFactory().get("/manifest.webmanifest")
    with mock.patch.object(views, "public_branding_for_host", return_value=school):
        response = views.web_manifest(request)
    manifest = json.loads(response.content)
    assert manifest["theme_color"] == "#123456"
    assert manifest["icons"][0]["src"] == views.LOGO_PATH


def _render_with_school(view: object, school: PublicSchoolBrand) -> str:
    request = RequestFactory().get("/")
    with mock.patch.object(views, "public_branding_for_host", return_value=school):
        return view(request).content.decode()


def _brand(primary: str = "#be029d", secondary: str = "#000000") -> PublicSchoolBrand:
    return PublicSchoolBrand(
        school_id=uuid4(),
        school_name="Founder Preview Academy",
        slug="preview-academy",
        motto="",
        primary_colour=primary,
        secondary_colour=secondary,
        has_logo=False,
    )


def test_a_schools_stored_colours_drive_its_shell_theme() -> None:
    """The colours a school saved appear as theme tokens on its own login and workspace."""
    school = _brand()
    for view in (views.tenant_login, views.tenant_shell):
        body = _render_with_school(view, school)
        assert 'id="zc-school-theme"' in body, view
        assert "--zc-colour-primary: #be029d;" in body, view
        assert "--zc-colour-secondary: #000000;" in body, view
        assert "--zc-colour-primary-strong:" in body, view
        assert "--zc-colour-primary-ink:" in body, view
        assert "--zc-colour-primary-contrast:" in body, view
        assert "--zc-colour-primary-tint:" in body, view
        assert "--zc-focus-ring:" in body, view


def test_the_school_theme_chooses_a_readable_foreground_without_changing_the_colour() -> None:
    body = _render_with_school(views.tenant_login, _brand(primary="#ffff00"))
    assert "--zc-colour-primary: #ffff00;" in body
    assert "--zc-colour-primary-contrast: #10201f;" in body
    # A bright colour yields a darkened ink for text, but the chosen colour itself is untouched.
    assert "--zc-colour-primary-ink: #ffff00;" not in body


def test_an_unknown_host_or_a_missing_colour_has_no_theme_override() -> None:
    """A generic login stays on the stylesheet's default tokens rather than inventing a school theme."""
    assert 'id="zc-school-theme"' not in _render(views.tenant_login)
    assert 'id="zc-school-theme"' not in _render_with_school(views.tenant_login, _brand(primary=""))


def test_a_non_canonical_stored_colour_is_never_emitted() -> None:
    """A value written before the canonical rule cannot reach the page as CSS."""
    body = _render_with_school(
        views.tenant_login, _brand(primary="red }, body { background: url(x)")
    )
    assert "url(x)" not in body
    assert 'id="zc-school-theme"' not in body


def _bootstrap_with_school(view: object, school: PublicSchoolBrand) -> dict:
    match = _BOOTSTRAP.search(_render_with_school(view, school))
    assert match is not None
    return json.loads(match.group(1))


def test_platform_pages_never_take_the_school_they_are_served_on() -> None:
    """The control plane is ZayClass's own app: a school's theme, logo and name never leak into it."""
    school = _brand()
    for view in (views.platform_login, views.platform_shell):
        body = _render_with_school(view, school)
        assert 'id="zc-school-theme"' not in body, view
        assert "--zc-colour-primary: #be029d" not in body, view
        assert "Founder Preview Academy" not in body, view
        assert _bootstrap_with_school(view, school)["school"] is None, view


def test_the_logo_route_fails_closed_without_a_store_or_an_object() -> None:
    request = RequestFactory().get("/branding/logo")
    with mock.patch.object(views, "binary_store", return_value=None):
        assert views.tenant_logo(request).status_code == 404
    with mock.patch.object(views, "school_logo_for_host", return_value=None):
        assert views.tenant_logo(request).status_code == 404


def test_the_logo_route_serves_public_branding_with_host_scoped_caching() -> None:
    request = RequestFactory().get("/branding/logo")
    with mock.patch.object(views, "school_logo_for_host", return_value=(b"png-bytes", "image/png")):
        response = views.tenant_logo(request)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["Vary"] == "Host"
    assert response["X-Content-Type-Options"] == "nosniff"


def test_manifest_names_the_school_when_the_host_resolves() -> None:
    school = PublicSchoolBrand(
        school_id=uuid4(),
        school_name="School A",
        slug="a",
        motto="",
        primary_colour="",
        secondary_colour="",
        has_logo=False,
    )
    request = RequestFactory().get("/manifest.webmanifest")
    with mock.patch.object(views, "public_branding_for_host", return_value=school):
        response = views.web_manifest(request)
    manifest = json.loads(response.content)
    assert manifest["name"].startswith("School A")
    assert manifest["short_name"] == "School A"


# The public shell is served to unauthenticated visitors. It may carry branding, the static URL and
# the CSRF token the login form must echo back - and nothing about a signed-in person. The token is
# not a credential: it only proves the form was minted by this origin.
_SENSITIVE_KEYS = {
    "email",
    "password",
    "token",
    "tokenHash",
    "secret",
    "permissions",
    "membership",
    "session",
    "sessionToken",
    "totp",
    "recovery",
}


def test_the_public_bootstrap_carries_no_authenticated_data() -> None:
    payload = _bootstrap(views.tenant_shell)
    assert payload["csrfToken"]
    assert not (_SENSITIVE_KEYS & set(payload))
    assert "@" not in json.dumps(payload)


def test_the_public_shell_sets_a_csrf_cookie_but_no_session() -> None:
    """The login form is minted with a CSRF cookie; visiting it authenticates nobody."""
    client = Client()
    with (
        override_settings(ALLOWED_HOSTS=["testserver"]),
        mock.patch.object(views, "public_branding_for_host", return_value=None),
    ):
        response = client.get("/login", SERVER_NAME="testserver")
    assert response.status_code == 200
    assert "csrftoken" in response.cookies
    assert "zayclass_session" not in response.cookies
    match = _BOOTSTRAP.search(response.content.decode())
    assert match is not None
    assert json.loads(match.group(1))["csrfToken"]


# Static accessibility checks. No browser engine or axe run in this environment, so the strongest
# automated evidence available is a parse of the rendered HTML: heading structure, an accessible name
# for every control, unique ids, labelled landmarks and the ARIA state of the account menu. A check that
# cannot run is not a pass; this is what can run, and it is deterministic and database-free.
class _Document(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.id_counts: dict[str, int] = {}
        self.label_targets: set[str] = set()
        self.controls: list[dict[str, str | None]] = []
        self.headings: list[str] = []
        self.landmarks: list[dict[str, str | None]] = []
        self.images: list[dict[str, str | None]] = []
        self.by_attr: dict[str, list[dict[str, str | None]]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record(tag, dict(attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record(tag, dict(attrs))

    def _record(self, tag: str, attributes: dict[str, str | None]) -> None:
        element_id = attributes.get("id")
        if element_id is not None:
            self.id_counts[element_id] = self.id_counts.get(element_id, 0) + 1
        if tag == "label":
            target = attributes.get("for")
            if target is not None:
                self.label_targets.add(target)
        if tag in ("input", "select", "textarea"):
            self.controls.append(attributes)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append(tag)
        if tag in ("nav", "aside"):
            self.landmarks.append(attributes)
        if tag == "img":
            self.images.append(attributes)
        for key in ("data-user-menu-trigger", "data-user-menu-panel"):
            if key in attributes:
                self.by_attr.setdefault(key, []).append(attributes)


def _document(view: object) -> _Document:
    document = _Document()
    document.feed(_render(view))
    return document


_SHELLS = (
    views.home,
    views.tenant_login,
    views.platform_login,
    views.tenant_shell,
    views.tenant_academics,
    views.tenant_people,
    views.tenant_account,
    views.tenant_student_card,
    views.tenant_onboarding,
    views.platform_shell,
)


def _has_accessible_name(attributes: dict[str, str | None], label_targets: set[str]) -> bool:
    if attributes.get("type") in {"hidden", "submit", "button", "reset", "image"}:
        return True
    if attributes.get("aria-label") or attributes.get("aria-labelledby"):
        return True
    element_id = attributes.get("id")
    return element_id is not None and element_id in label_targets


def test_every_shell_has_exactly_one_h1() -> None:
    for view in _SHELLS:
        document = _document(view)
        assert document.headings.count("h1") == 1, view


def test_every_heading_level_has_a_preceding_parent_level() -> None:
    for view in _SHELLS:
        document = _document(view)
        previous = 0
        for heading in document.headings:
            level = int(heading[1])
            assert level <= previous + 1, (view, heading)
            previous = level


def test_every_form_control_has_an_accessible_name() -> None:
    for view in _SHELLS:
        document = _document(view)
        for control in document.controls:
            assert _has_accessible_name(control, document.label_targets), (view, control)


def test_labels_target_controls_that_exist_and_ids_are_unique() -> None:
    for view in _SHELLS:
        document = _document(view)
        for target in document.label_targets:
            assert target in document.id_counts, (view, target)
        duplicates = {name for name, count in document.id_counts.items() if count > 1}
        assert not duplicates, (view, duplicates)


def test_landmarks_are_labelled_and_images_have_alt() -> None:
    for view in _SHELLS:
        document = _document(view)
        for landmark in document.landmarks:
            assert landmark.get("aria-label"), (view, landmark)
        for image in document.images:
            assert "alt" in image, (view, image)


def test_the_account_menu_declares_its_aria_state() -> None:
    for view in (views.tenant_shell, views.platform_shell):
        document = _document(view)
        triggers = document.by_attr["data-user-menu-trigger"]
        panels = document.by_attr["data-user-menu-panel"]
        assert len(triggers) == 1
        assert len(panels) == 1
        assert triggers[0]["aria-haspopup"] == "menu"
        assert triggers[0]["aria-expanded"] == "false"
        assert panels[0]["role"] == "menu"
        assert "hidden" in panels[0]


def test_the_manifest_carries_the_install_prerequisites_and_resolves_its_icons() -> None:
    request = RequestFactory().get("/manifest.webmanifest")
    with mock.patch.object(views, "public_branding_for_host", return_value=None):
        manifest = json.loads(views.web_manifest(request).content)
    for key in (
        "name",
        "short_name",
        "start_url",
        "scope",
        "display",
        "theme_color",
        "background_color",
        "icons",
    ):
        assert manifest[key], key
    static_dir = Path(views.__file__).resolve().parents[1] / "web" / "static"
    for icon in manifest["icons"]:
        relative = str(icon["src"]).removeprefix("/static/")
        assert (static_dir / relative).is_file(), icon["src"]


def test_the_service_worker_is_root_scoped_and_caches_only_static_assets() -> None:
    request = RequestFactory().get("/service-worker.js")
    response = views.service_worker(request)
    assert response["Content-Type"].startswith("application/javascript")
    assert response["Cache-Control"] == "no-cache"
    body = response.content.decode()
    # A cached API, HTML or authenticated page could serve one person's data to the next on a shared
    # device. The worker matches a static prefix and a fixed asset-extension list, and nothing else.
    assert "platform-api" not in body
    assert "/api/" not in body
    assert "text/html" not in body
    for extension in (".css", ".js", ".svg", ".woff2"):
        assert f'url.pathname.endsWith("{extension}")' in body
