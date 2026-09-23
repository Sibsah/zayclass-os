// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

import { clearChildren } from "./dom.js";

/**
 * Navigation is presentation only. The registry lists delivered surfaces; an entry is hidden without
 * its permission, but the server stays authoritative regardless of what is shown, so hiding an entry
 * is never an authorization control. A module with no delivered capability is absent rather than
 * shown disabled, so the navigation never promises a surface that does not exist.
 */

export interface NavEntry {
  label: string;
  href: string;
  permission: string | null;
}

export interface NavGroup {
  label: string | null;
  entries: readonly NavEntry[];
}

export const NAV_REGISTRY: readonly NavGroup[] = [
  {
    label: null,
    entries: [{ label: "Dashboard", href: "/app/", permission: null }],
  },
  {
    label: "People",
    entries: [
      { label: "Students", href: "/app/people/students/", permission: "enrollment.view_student_list" },
      {
        label: "Parents and guardians",
        href: "/app/people/guardians/",
        permission: "enrollment.view_guardian_profile",
      },
      { label: "Staff", href: "/app/people/staff/", permission: "staff.view_directory" },
    ],
  },
  {
    label: "Academics",
    entries: [
      {
        label: "Sessions & terms",
        href: "/app/academics/sessions/",
        permission: "academics.view_structure",
      },
      {
        label: "Classes & arms",
        href: "/app/academics/classes/",
        permission: "academics.view_structure",
      },
      {
        label: "Subjects",
        href: "/app/academics/subjects/",
        permission: "academics.view_structure",
      },
      {
        label: "Departments",
        href: "/app/academics/departments/",
        permission: "academics.view_structure",
      },
      {
        label: "Teaching assignments",
        href: "/app/academics/teaching-assignments/",
        permission: "academics.view_structure",
      },
    ],
  },
  {
    label: "Attendance",
    entries: [
      {
        label: "Daily attendance",
        href: "/app/attendance/",
        permission: "attendance.view_student_attendance",
      },
    ],
  },
  {
    label: null,
    entries: [{ label: "Account & security", href: "/app/account/", permission: null }],
  },
];

/**
 * Dashboard quick actions. Each is a convenience link into the focused workspace that already owns
 * the action and is shown only when the same codename the server requires is present. The API remains
 * authoritative: hiding an action grants nothing, and a visible action still fails closed without the
 * permission.
 */
export const QUICK_ACTIONS: readonly NavEntry[] = [
  { label: "Add Student", href: "/app/people/students/", permission: "enrollment.create_student" },
  {
    label: "Add Guardian",
    href: "/app/people/guardians/",
    permission: "enrollment.manage_guardian_profile",
  },
  { label: "Add Staff", href: "/app/people/staff/", permission: "staff.manage_profile" },
  { label: "Add Class", href: "/app/academics/classes/", permission: "academics.manage_class" },
  { label: "Add Subject", href: "/app/academics/subjects/", permission: "academics.manage_subject" },
  { label: "Configure Academics", href: "/app/academics/", permission: "academics.view_structure" },
];

function grantedList(permissions: unknown): string[] {
  return Array.isArray(permissions) ? permissions.filter((value): value is string => typeof value === "string") : [];
}

function isVisible(entry: NavEntry, granted: readonly string[]): boolean {
  return entry.permission === null || granted.includes(entry.permission);
}

function isCurrent(href: string): boolean {
  const here = window.location.pathname;
  return here === href;
}

function navLink(entry: NavEntry): HTMLAnchorElement {
  const link = document.createElement("a");
  link.className = "zc-nav__link";
  link.href = entry.href;
  link.textContent = entry.label;
  if (isCurrent(entry.href)) {
    link.setAttribute("aria-current", "page");
  }
  return link;
}

export function renderNav(container: Element | null, permissions: unknown): void {
  if (container === null) {
    return;
  }
  const sidebar = container.closest(".zc-sidebar");
  const emptyNote = sidebar === null ? null : sidebar.querySelector<HTMLElement>("[data-nav-empty]");
  clearChildren(container);

  const granted = grantedList(permissions);
  let shown = 0;

  NAV_REGISTRY.forEach((group, index) => {
    const visible = group.entries.filter((entry) => isVisible(entry, granted));
    if (visible.length === 0) {
      return;
    }
    if (group.label === null) {
      for (const entry of visible) {
        const item = document.createElement("li");
        item.className = "zc-nav__item";
        item.appendChild(navLink(entry));
        container.appendChild(item);
        shown += 1;
      }
      return;
    }
    const item = document.createElement("li");
    item.className = "zc-nav__group";
    const labelId = "zc-nav-group-" + String(index);
    const label = document.createElement("p");
    label.className = "zc-nav__group-label";
    label.id = labelId;
    label.textContent = group.label;
    const list = document.createElement("ul");
    list.className = "zc-nav__list";
    list.setAttribute("aria-labelledby", labelId);
    for (const entry of visible) {
      const child = document.createElement("li");
      child.className = "zc-nav__item";
      child.appendChild(navLink(entry));
      list.appendChild(child);
      shown += 1;
    }
    item.append(label, list);
    container.appendChild(item);
  });

  if (emptyNote !== null) {
    emptyNote.hidden = shown > 0;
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

export function renderQuickActions(container: Element | null, permissions: unknown): void {
  if (container === null) {
    return;
  }
  clearChildren(container);
  const granted = grantedList(permissions);
  const visible = QUICK_ACTIONS.filter((entry) => isVisible(entry, granted));
  for (const entry of visible) {
    const link = document.createElement("a");
    link.className = "zc-button zc-button--quiet";
    link.href = entry.href;
    link.textContent = entry.label;
    container.appendChild(link);
  }
  (container as HTMLElement).hidden = visible.length === 0;
}

/**
 * The mobile navigation drawer. The sidebar is always visible on a wide screen; on a narrow one it is
 * closed until the hamburger opens it, and it closes on the scrim, Escape or following a link. This is
 * layout only: the links it contains are the same links the wide layout shows.
 */
export function initNavigationDrawer(): void {
  const shell = document.querySelector<HTMLElement>(".zc-shell");
  const toggle = document.querySelector<HTMLElement>("[data-nav-toggle]");
  if (shell === null || toggle === null) {
    return;
  }
  const scrim = document.querySelector<HTMLElement>("[data-nav-scrim]");
  const setOpen = (open: boolean): void => {
    shell.classList.toggle("zc-shell--nav-open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (scrim !== null) {
      scrim.hidden = !open;
    }
  };
  toggle.addEventListener("click", () => {
    setOpen(!shell.classList.contains("zc-shell--nav-open"));
  });
  if (scrim !== null) {
    scrim.addEventListener("click", () => setOpen(false));
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setOpen(false);
    }
  });
  const nav = document.querySelector<HTMLElement>("[data-nav]");
  if (nav !== null) {
    nav.addEventListener("click", (event) => {
      const target = event.target;
      if (target instanceof Element && target.closest("a") !== null) {
        setOpen(false);
      }
    });
  }
}
