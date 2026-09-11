// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The account menu. Opening and closing is presentation only; every action it exposes is separately
 * authorized by the API. Returns a controller so the logout handler can close it first.
 */

export interface MenuController {
  close(returnFocus: boolean): void;
}

export function initUserMenu(): MenuController | null {
  const menu = document.querySelector<HTMLElement>("[data-user-menu]");
  if (menu === null) {
    return null;
  }
  const triggerEl = menu.querySelector<HTMLElement>("[data-user-menu-trigger]");
  const panelEl = menu.querySelector<HTMLElement>("[data-user-menu-panel]");
  if (triggerEl === null || panelEl === null) {
    return null;
  }
  const trigger: HTMLElement = triggerEl;
  const panel: HTMLElement = panelEl;

  function open(): void {
    panel.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    const first = panel.querySelector<HTMLElement>("[role='menuitem']");
    if (first !== null) {
      first.focus();
    }
  }

  function close(returnFocus: boolean): void {
    panel.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (returnFocus) {
      trigger.focus();
    }
  }

  trigger.addEventListener("click", () => {
    if (panel.hidden) {
      open();
    } else {
      close(false);
    }
  });

  document.addEventListener("click", (event) => {
    if (!panel.hidden && event.target instanceof Node && !menu.contains(event.target)) {
      close(false);
    }
  });

  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) {
      close(true);
    }
  });

  panel.addEventListener("focusout", () => {
    window.setTimeout(() => {
      if (!panel.hidden && !menu.contains(document.activeElement)) {
        close(false);
      }
    }, 0);
  });

  return { close };
}
