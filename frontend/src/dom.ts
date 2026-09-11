// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Small DOM helpers shared by the shell modules. Every one writes through `textContent`, so a value
 * the server returns can never become executable markup.
 */

export function setAlert(element: HTMLElement | null, message: string, variant?: string): void {
  if (element === null) {
    return;
  }
  element.textContent = message;
  element.className = "zc-alert zc-alert--" + (variant ?? "error");
  element.hidden = false;
}

export function clearAlert(element: HTMLElement | null): void {
  if (element === null) {
    return;
  }
  element.textContent = "";
  element.hidden = true;
}

export function clearChildren(element: Element): void {
  while (element.firstChild !== null) {
    element.removeChild(element.firstChild);
  }
}

export function setText(selector: string, value: string | undefined): void {
  const element = document.querySelector(selector);
  if (element !== null && value) {
    element.textContent = value;
  }
}
