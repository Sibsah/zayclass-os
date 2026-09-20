// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { setAlert, setText } from "./dom.js";
import { apiFetch } from "./http.js";
import { initialOf } from "./format.js";
import { renderNav, renderPermissions, renderQuickActions, initNavigationDrawer } from "./navigation.js";
import { applySession, renderSessions } from "./sessions.js";
import { initSecurityCard } from "./mfa.js";
import { initAcademics } from "./academics.js";
import { initDashboard } from "./dashboard.js";
import { initPeople } from "./people.js";
import { initUserMenu } from "./account-menu.js";
import { landingPathForActivationState } from "./onboarding-model.js";
/** Logout --------------------------------------------------------------------------------------- */
export function initLogout(config, menu) {
    const buttons = Array.from(document.querySelectorAll("[data-logout]"));
    if (buttons.length === 0 || typeof config.logoutUrl !== "string") {
        return;
    }
    const logoutUrl = config.logoutUrl;
    for (const button of buttons) {
        button.addEventListener("click", () => {
            void (async () => {
                if (menu !== null) {
                    menu.close(false);
                }
                button.disabled = true;
                try {
                    await apiFetch(logoutUrl, { method: "POST" });
                }
                catch {
                    // A failed call still ends the local session intent; the cookie is cleared by the server when
                    // reachable, and redirecting to sign-in is the safe outcome either way.
                }
                window.location.assign(config.loginPath ?? "/");
            })();
        });
    }
}
/** Shell --------------------------------------------------------------------------------------- */
/**
 * The onboarding URL a non-active school must return to, or null when the workspace is the right page.
 *
 * The bound school's lifecycle comes from the server's activation read, never from a frontend guess,
 * so a school still being set up cannot be shown the workspace by navigating straight to it. The read
 * is best-effort: a failure leaves the member in the shell, which still authorizes every call.
 */
async function onboardingRedirect(config) {
    if (typeof config.activationUrl !== "string") {
        return null;
    }
    try {
        const state = await apiFetch(config.activationUrl);
        if (!state.ok || state.data === null || typeof state.data !== "object") {
            return null;
        }
        const landing = landingPathForActivationState(state.data, {
            shellPath: config.shellPath,
            onboardingPath: config.onboardingPath,
        });
        return landing === (config.shellPath ?? "/") ? null : landing;
    }
    catch {
        return null;
    }
}
export async function initShell(config) {
    const shell = document.querySelector("[data-shell]");
    if (shell === null || typeof config.meUrl !== "string") {
        return;
    }
    const menu = initUserMenu();
    initNavigationDrawer();
    initLogout(config, menu);
    try {
        const result = await apiFetch(config.meUrl);
        if (result.status === 401 || result.status === 403 || result.status === 404) {
            // A missing, expired, revoked or host-mismatched session all fail tenant resolution as
            // not-found, which is deliberate: a uniform denial is not a host-enumeration oracle. For the
            // shell they mean the same thing, so any of them returns the browser to sign-in.
            window.location.assign(config.loginPath ?? "/");
            return;
        }
        if (!result.ok || result.data === null || typeof result.data !== "object") {
            setAlert(document.getElementById("zc-session-banner"), "Your workspace could not be loaded. Refresh to try again.", "error");
            return;
        }
        const onboarding = await onboardingRedirect(config);
        if (onboarding !== null) {
            window.location.assign(onboarding);
            return;
        }
        const context = result.data;
        const principal = context.principal ?? {};
        const email = principal.email ?? "";
        const school = context.school ?? null;
        setText("[data-greeting]", "Welcome, " + (email || "there"));
        setText("[data-user-email]", email);
        setText("[data-user-email-full]", email);
        setText("[data-user-initial]", initialOf(email));
        setText("[data-account-email]", email || "Signed in");
        if (school !== null) {
            setText("[data-user-school]", school.name);
            setText("[data-school-line]", school.name);
            setText("[data-account-school]", school.name);
        }
        renderPermissions(document.querySelector("[data-permission-list]"), context.permissions);
        renderNav(document.querySelector("[data-nav]"), context.permissions);
        renderQuickActions(document.querySelector("[data-quick-actions]"), context.permissions);
        applySession(context.session);
        initSecurityCard(config, context);
        if (document.querySelector("[data-academics]") !== null) {
            // The screen reuses the permission set this call already resolved, so it never re-fetches the
            // session. Like the navigation, the gating it does is convenience; the API is authoritative.
            initAcademics(config, context.permissions);
        }
        if (document.querySelector("[data-people]") !== null) {
            initPeople(config, context.permissions);
        }
        if (document.querySelector("[data-dashboard]") !== null) {
            // The dashboard fetches its own summary; it is a secondary read, so a failure is contained by
            // the module and never blocks the rest of the workspace from loading.
            void initDashboard(config);
        }
    }
    catch {
        setAlert(document.getElementById("zc-session-banner"), "The server could not be reached. Refresh to try again.", "error");
        return;
    }
    if (typeof config.sessionsUrl === "string" && document.querySelector("[data-session-list]") !== null) {
        try {
            const listing = await apiFetch(config.sessionsUrl);
            const data = listing.data;
            const sessions = data !== null && typeof data === "object" ? data.sessions : undefined;
            if (listing.ok && Array.isArray(sessions)) {
                renderSessions(document.querySelector("[data-session-list]"), sessions, config);
            }
            else if (listing.status === 401 || listing.status === 403 || listing.status === 404) {
                window.location.assign(config.loginPath ?? "/");
            }
        }
        catch {
            // The session list is a secondary read; the shell already loaded, so a failure here must not
            // replace the workspace with an error.
        }
    }
}
