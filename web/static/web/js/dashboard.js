// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The initial Owner dashboard: a read-only summary of the bound school.
 *
 * It is progressive enhancement. The API is the boundary and decides every authorization: a metric the
 * caller may not read is omitted by the server, and this module renders only what it is given. It
 * never computes a count, never trusts a school id from anywhere but the server payload, and writes
 * every value through `textContent`, so a school name can never become executable markup.
 */
import { clearChildren, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
function readPeriod(value) {
    if (value === null || typeof value !== "object") {
        return null;
    }
    const record = value;
    return { name: typeof record.name === "string" ? record.name : "" };
}
function renderAcademic(target, sessionValue, termValue) {
    if (target === null) {
        return;
    }
    const session = readPeriod(sessionValue);
    const term = readPeriod(termValue);
    const parts = [];
    parts.push(session === null || session.name === ""
        ? "No current session is set up"
        : "Current session: " + session.name);
    if (term !== null && term.name !== "") {
        parts.push("Current period: " + term.name);
    }
    target.textContent = parts.join(". ") + ".";
    target.hidden = false;
}
function renderMetrics(target, value) {
    if (target === null) {
        return 0;
    }
    clearChildren(target);
    const records = Array.isArray(value) ? value : [];
    let rendered = 0;
    for (const item of records) {
        if (item === null || typeof item !== "object") {
            continue;
        }
        const record = item;
        const label = typeof record.label === "string" ? record.label : "";
        const count = typeof record.value === "number" ? record.value : null;
        if (label === "" || count === null) {
            continue;
        }
        const entry = document.createElement("li");
        entry.className = "zc-metric";
        const valueEl = document.createElement("span");
        valueEl.className = "zc-metric__value";
        valueEl.textContent = String(count);
        const labelEl = document.createElement("span");
        labelEl.className = "zc-metric__label";
        labelEl.textContent = label;
        entry.append(valueEl, labelEl);
        target.appendChild(entry);
        rendered += 1;
    }
    target.hidden = rendered === 0;
    return rendered;
}
// Only an in-app destination is ever turned into a link. The server composes these, but a href is
// still validated here so a hostile value can never become an off-site or script navigation.
function safeHref(value) {
    if (typeof value !== "string" || !value.startsWith("/app/")) {
        return null;
    }
    return value;
}
function renderAttention(container, list, value) {
    if (container === null || list === null) {
        return;
    }
    clearChildren(list);
    const records = Array.isArray(value) ? value : [];
    let rendered = 0;
    for (const item of records) {
        if (item === null || typeof item !== "object") {
            continue;
        }
        const record = item;
        const label = typeof record.label === "string" ? record.label : "";
        const href = safeHref(record.href);
        if (label === "" || href === null) {
            continue;
        }
        const entry = document.createElement("li");
        const link = document.createElement("a");
        link.className = "zc-attention__item";
        link.href = href;
        const text = document.createElement("span");
        text.textContent = label;
        const arrow = document.createElement("span");
        arrow.className = "zc-attention__arrow";
        arrow.setAttribute("aria-hidden", "true");
        arrow.textContent = "→";
        link.append(text, arrow);
        entry.appendChild(link);
        list.appendChild(entry);
        rendered += 1;
    }
    container.hidden = rendered === 0;
}
export async function initDashboard(config) {
    const section = document.querySelector("[data-dashboard]");
    if (section === null) {
        return;
    }
    const status = section.querySelector("[data-dashboard-status]");
    const alertBox = section.querySelector("[data-dashboard-alert]");
    const academic = section.querySelector("[data-dashboard-academic]");
    const metricsList = section.querySelector("[data-dashboard-metrics]");
    const attention = section.querySelector("[data-dashboard-attention]");
    const attentionList = section.querySelector("[data-dashboard-attention-list]");
    const emptyNote = section.querySelector("[data-dashboard-empty]");
    if (typeof config.dashboardUrl !== "string") {
        if (status !== null) {
            status.hidden = true;
        }
        if (emptyNote !== null) {
            emptyNote.hidden = false;
        }
        return;
    }
    try {
        const result = await apiFetch(config.dashboardUrl);
        if (result.status === 401 || result.status === 403 || result.status === 404) {
            // A missing, expired or host-mismatched session all resolve as not-found; for the dashboard they
            // mean the same thing, so the browser returns to sign-in.
            window.location.assign(config.loginPath ?? "/login");
            return;
        }
        if (!result.ok || result.data === null || typeof result.data !== "object") {
            if (status !== null) {
                status.hidden = true;
            }
            setAlert(alertBox, "Your school summary could not be loaded. Refresh to try again.", "error");
            return;
        }
        const data = result.data;
        renderAcademic(academic, data.current_session, data.current_term);
        const rendered = renderMetrics(metricsList, data.metrics);
        renderAttention(attention, attentionList, data.attention);
        if (status !== null) {
            status.hidden = true;
        }
        if (rendered === 0 && emptyNote !== null) {
            emptyNote.hidden = false;
        }
    }
    catch {
        if (status !== null) {
            status.hidden = true;
        }
        setAlert(alertBox, "The server could not be reached. Refresh to try again.", "error");
    }
}
