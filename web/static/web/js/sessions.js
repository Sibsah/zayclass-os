// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { clearChildren } from "./dom.js";
import { mutationFailureMessage } from "./errors.js";
import { apiFetch } from "./http.js";
import { formatWhen, SESSION_WARNING_SECONDS, secondsUntil, sessionWarningMessage } from "./format.js";
export function applySession(session) {
    const banner = document.getElementById("zc-session-banner");
    if (banner === null || session === null || typeof session !== "object") {
        return;
    }
    const { expires_at: expiresAt } = session;
    const value = typeof expiresAt === "string" ? expiresAt : undefined;
    const secondsLeft = secondsUntil(value, Date.now());
    if (secondsLeft === null || secondsLeft > SESSION_WARNING_SECONDS) {
        return;
    }
    banner.textContent = sessionWarningMessage(secondsLeft);
    banner.hidden = false;
}
function sessionAlert(message) {
    const banner = document.getElementById("zc-session-banner");
    if (banner !== null) {
        banner.textContent = message;
        banner.className = "zc-alert zc-alert--error";
        banner.hidden = false;
    }
}
export function renderSessions(container, sessions, config) {
    if (container === null) {
        return;
    }
    clearChildren(container);
    const list = Array.isArray(sessions)
        ? sessions.filter((row) => row !== null && typeof row === "object")
        : [];
    if (list.length === 0) {
        const empty = document.createElement("li");
        empty.className = "zc-session zc-session--empty";
        empty.textContent = "No active sessions reported.";
        container.appendChild(empty);
        return;
    }
    list.forEach((session) => {
        const item = document.createElement("li");
        item.className = "zc-session";
        const meta = document.createElement("div");
        meta.className = "zc-session__meta";
        const label = document.createElement("strong");
        label.textContent = (session.device_label || "Unknown device") + (session.current ? " (this device)" : "");
        const detail = document.createElement("span");
        detail.className = "zc-muted";
        detail.textContent =
            "Created " + formatWhen(session.created_at) + " · last active " + formatWhen(session.last_seen_at);
        meta.appendChild(label);
        meta.appendChild(detail);
        item.appendChild(meta);
        if (session.current) {
            const badge = document.createElement("span");
            badge.className = "zc-badge";
            badge.textContent = "Current";
            item.appendChild(badge);
            container.appendChild(item);
            return;
        }
        if (typeof session.id !== "string" || typeof config.sessionsUrl !== "string") {
            container.appendChild(item);
            return;
        }
        const sessionId = session.id;
        const revoke = document.createElement("button");
        revoke.type = "button";
        revoke.className = "zc-button zc-button--quiet";
        revoke.textContent = "Revoke";
        revoke.addEventListener("click", async () => {
            revoke.disabled = true;
            revoke.textContent = "Revoking…";
            try {
                const url = config.sessionsUrl + "/" + encodeURIComponent(sessionId) + "/revoke";
                const result = await apiFetch(url, { method: "POST" });
                if (result.ok) {
                    item.remove();
                    return;
                }
                if (result.status === 401) {
                    window.location.assign(config.loginPath ?? "/");
                    return;
                }
                sessionAlert(mutationFailureMessage(result.status, result.data, "That session could not be revoked."));
            }
            catch {
                sessionAlert("The server could not be reached. Refresh and try again.");
            }
            finally {
                revoke.disabled = false;
                revoke.textContent = "Revoke";
            }
        });
        item.appendChild(revoke);
        container.appendChild(item);
    });
}
