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
import type { BootstrapConfig } from "./bootstrap.js";

interface NamedPeriod {
  name: string;
}

function readPeriod(value: unknown): NamedPeriod | null {
  if (value === null || typeof value !== "object") {
    return null;
  }
  const record = value as Record<string, unknown>;
  return { name: typeof record.name === "string" ? record.name : "" };
}

function renderAcademic(
  target: HTMLElement | null,
  sessionValue: unknown,
  termValue: unknown,
): void {
  if (target === null) {
    return;
  }
  const session = readPeriod(sessionValue);
  const term = readPeriod(termValue);
  const parts: string[] = [];
  parts.push(
    session === null || session.name === ""
      ? "No current session is set up"
      : "Current session: " + session.name,
  );
  if (term !== null && term.name !== "") {
    parts.push("Current period: " + term.name);
  }
  target.textContent = parts.join(". ") + ".";
  target.hidden = false;
}

function renderMetrics(target: HTMLElement | null, value: unknown): number {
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
    const record = item as Record<string, unknown>;
    const label = typeof record.label === "string" ? record.label : "";
    const count = typeof record.value === "number" ? record.value : null;
    if (label === "" || count === null) {
      continue;
    }
    const entry = document.createElement("li");
    entry.className = "zc-tag";
    entry.textContent = label + ": " + String(count);
    target.appendChild(entry);
    rendered += 1;
  }
  target.hidden = rendered === 0;
  return rendered;
}

export async function initDashboard(config: BootstrapConfig): Promise<void> {
  const section = document.querySelector<HTMLElement>("[data-dashboard]");
  if (section === null) {
    return;
  }
  const status = section.querySelector<HTMLElement>("[data-dashboard-status]");
  const alertBox = section.querySelector<HTMLElement>("[data-dashboard-alert]");
  const academic = section.querySelector<HTMLElement>("[data-dashboard-academic]");
  const metricsList = section.querySelector<HTMLElement>("[data-dashboard-metrics]");
  const emptyNote = section.querySelector<HTMLElement>("[data-dashboard-empty]");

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
    const data = result.data as Record<string, unknown>;
    renderAcademic(academic, data.current_session, data.current_term);
    const rendered = renderMetrics(metricsList, data.metrics);
    if (status !== null) {
      status.hidden = true;
    }
    if (rendered === 0 && emptyNote !== null) {
      emptyNote.hidden = false;
    }
  } catch {
    if (status !== null) {
      status.hidden = true;
    }
    setAlert(alertBox, "The server could not be reached. Refresh to try again.", "error");
  }
}
