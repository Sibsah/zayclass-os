// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * Small DOM helpers shared by the shell modules. Every one writes through `textContent`, so a value
 * the server returns can never become executable markup.
 */
export function setAlert(element, message, variant) {
    if (element === null) {
        return;
    }
    element.textContent = message;
    element.className = "zc-alert zc-alert--" + (variant ?? "error");
    element.hidden = false;
}
export function clearAlert(element) {
    if (element === null) {
        return;
    }
    element.textContent = "";
    element.hidden = true;
}
export function clearChildren(element) {
    while (element.firstChild !== null) {
        element.removeChild(element.firstChild);
    }
}
export function setText(selector, value) {
    const element = document.querySelector(selector);
    if (element !== null && value) {
        element.textContent = value;
    }
}
