// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

import { clearChildren } from "./dom.js";

/**
 * Navigation is presentation only. The registry lists delivered surfaces; an entry is hidden without
 * its permission, but the server stays authoritative regardless of what is shown, so hiding an entry
 * is never an authorization control.
 */

export interface NavEntry {
  label: string;
  href: string;
  permission: string | null;
}

export const NAV_REGISTRY: readonly NavEntry[] = [
  { label: "Academics", href: "/app/academics/", permission: "academics.view_structure" },
  { label: "People", href: "/app/people/", permission: "enrollment.view_student_list" },
];

function grantedList(permissions: unknown): string[] {
  return Array.isArray(permissions) ? permissions.filter((value): value is string => typeof value === "string") : [];
}

export function renderNav(container: Element | null, permissions: unknown): void {
  if (container === null) {
    return;
  }
  const sidebar = container.closest(".zc-sidebar");
  const emptyNote = sidebar === null ? null : sidebar.querySelector<HTMLElement>("[data-nav-empty]");
  clearChildren(container);

  const granted = grantedList(permissions);
  const visible = NAV_REGISTRY.filter((entry) => entry.permission === null || granted.includes(entry.permission));

  if (visible.length === 0) {
    if (emptyNote !== null) {
      emptyNote.hidden = false;
    }
    return;
  }
  visible.forEach((entry) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.className = "zc-nav__link";
    link.href = entry.href;
    link.textContent = entry.label;
    item.appendChild(link);
    container.appendChild(item);
  });
  if (emptyNote !== null) {
    emptyNote.hidden = true;
  }
}

export function renderPermissions(container: Element | null, permissions: unknown): void {
  if (container === null) {
    return;
  }
  clearChildren(container);
  const granted = grantedList(permissions);
  if (granted.length === 0) {
    const item = document.createElement("li");
    item.className = "zc-tag";
    item.textContent = "No capabilities reported";
    container.appendChild(item);
    return;
  }
  granted.forEach((permission) => {
    const item = document.createElement("li");
    item.className = "zc-tag";
    item.textContent = permission;
    container.appendChild(item);
  });
}
