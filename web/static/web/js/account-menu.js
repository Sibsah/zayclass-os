// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
export function initUserMenu() {
    const menu = document.querySelector("[data-user-menu]");
    if (menu === null) {
        return null;
    }
    const triggerEl = menu.querySelector("[data-user-menu-trigger]");
    const panelEl = menu.querySelector("[data-user-menu-panel]");
    if (triggerEl === null || panelEl === null) {
        return null;
    }
    const trigger = triggerEl;
    const panel = panelEl;
    function open() {
        panel.hidden = false;
        trigger.setAttribute("aria-expanded", "true");
        const first = panel.querySelector("[role='menuitem']");
        if (first !== null) {
            first.focus();
        }
    }
    function close(returnFocus) {
        panel.hidden = true;
        trigger.setAttribute("aria-expanded", "false");
        if (returnFocus) {
            trigger.focus();
        }
    }
    trigger.addEventListener("click", () => {
        if (panel.hidden) {
            open();
        }
        else {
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
