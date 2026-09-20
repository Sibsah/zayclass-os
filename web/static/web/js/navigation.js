// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { clearChildren } from "./dom.js";
export const NAV_REGISTRY = [
    { label: "Dashboard", href: "/app/", permission: null },
    { label: "Academics", href: "/app/academics/", permission: "academics.view_structure" },
    { label: "People", href: "/app/people/", permission: "enrollment.view_student_list" },
];
/**
 * Dashboard quick actions. Each is a convenience link into the surface that already owns the action and
 * is shown only when the same codename the server requires is present. The API remains authoritative:
 * hiding an action grants nothing, and a visible action still fails closed without the permission.
 */
export const QUICK_ACTIONS = [
    { label: "Add Student", href: "/app/people/#zc-people-students", permission: "enrollment.create_student" },
    { label: "Add Guardian", href: "/app/people/#zc-people-guardians", permission: "enrollment.manage_guardian_profile" },
    { label: "Add Staff", href: "/app/people/#zc-people-staff", permission: "staff.manage_profile" },
    { label: "Add Class", href: "/app/academics/", permission: "academics.manage_class" },
    { label: "Add Subject", href: "/app/academics/", permission: "academics.manage_subject" },
    { label: "Configure Academics", href: "/app/academics/", permission: "academics.view_structure" },
];
function grantedList(permissions) {
    return Array.isArray(permissions) ? permissions.filter((value) => typeof value === "string") : [];
}
export function renderNav(container, permissions) {
    if (container === null) {
        return;
    }
    const sidebar = container.closest(".zc-sidebar");
    const emptyNote = sidebar === null ? null : sidebar.querySelector("[data-nav-empty]");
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
export function renderPermissions(container, permissions) {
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
export function renderQuickActions(container, permissions) {
    if (container === null) {
        return;
    }
    clearChildren(container);
    const granted = grantedList(permissions);
    const visible = QUICK_ACTIONS.filter((entry) => entry.permission === null || granted.includes(entry.permission));
    for (const entry of visible) {
        const link = document.createElement("a");
        link.className = "zc-button zc-button--quiet";
        link.href = entry.href;
        link.textContent = entry.label;
        container.appendChild(link);
    }
    container.hidden = visible.length === 0;
}
