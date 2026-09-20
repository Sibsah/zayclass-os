// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The one place a school-facing write confirms a fresh authenticator code.
 *
 * A permission the matrix marks ``[U]`` requires a current code; sign-in is not step-up, so the first
 * sensitive save after signing in is refused with the canonical ``step_up_required``. That refusal is
 * *not* a permission denial, and every screen that writes must present it the same way: explain that
 * recent confirmation is needed, take the code through the accepted step-up endpoint, and replay the
 * exact same request once confirmed. The code is read from the input, posted, and cleared immediately;
 * it is never cached, never persisted, and never used to authorize anything on the client - the retry
 * is an ordinary call the server re-authorizes in full.
 *
 * The dialog is created on demand and shared for the page's lifetime, so a screen that writes once
 * need not carry the markup, and two screens on one page cannot race two prompts.
 */

import type { BootstrapConfig } from "./bootstrap.js";
import { errorCode, stepUpFailureMessage } from "./errors.js";
import { apiFetch, type ApiOptions, type ApiResult } from "./http.js";

export interface SensitiveClient {
  /**
   * Fetch a sensitive endpoint, confirming a current code once and replaying the identical request if
   * the server answers ``step_up_required``. Any other answer - success, denial, conflict, validation
   * - is returned untouched.
   */
  sensitiveFetch(url: string, options?: ApiOptions): Promise<ApiResult>;
}

export function createSensitiveClient(config: BootstrapConfig): SensitiveClient {
  const stepUpUrl = config.stepUpUrl;
  let dialog: HTMLDialogElement | null = null;
  let codeInput: HTMLInputElement | null = null;
  let notice: HTMLElement | null = null;
  let confirmButton: HTMLButtonElement | null = null;
  let resolveConfirmation: ((confirmed: boolean) => void) | null = null;
  let pending: Promise<boolean> | null = null;

  function setNotice(text: string): void {
    if (notice !== null) {
      notice.textContent = text;
      notice.hidden = text === "";
    }
  }

  function settle(confirmed: boolean): void {
    pending = null;
    if (resolveConfirmation === null) {
      return;
    }
    const resolve = resolveConfirmation;
    resolveConfirmation = null;
    if (dialog !== null && dialog.open) {
      dialog.close();
    }
    resolve(confirmed);
  }

  async function submitCode(): Promise<void> {
    if (codeInput === null || confirmButton === null || typeof stepUpUrl !== "string") {
      return;
    }
    const code = codeInput.value.trim();
    if (code === "") {
      setNotice("Enter the current code from your authenticator app.");
      codeInput.focus();
      return;
    }
    confirmButton.disabled = true;
    try {
      const result = await apiFetch(stepUpUrl, { method: "POST", body: { code } });
      // The value is dropped the moment it has been used, whether or not it was accepted.
      codeInput.value = "";
      if (result.ok) {
        settle(true);
        return;
      }
      setNotice(stepUpFailureMessage(result.status));
    } catch {
      setNotice("The server could not be reached. Check your connection and try again.");
    } finally {
      confirmButton.disabled = false;
    }
  }

  function build(): void {
    if (dialog !== null) {
      return;
    }
    const element = document.createElement("dialog");
    element.className = "zc-dialog";

    const title = document.createElement("h2");
    title.id = "zc-stepup-dialog-title";
    title.textContent = "Confirm it's you";
    element.setAttribute("aria-labelledby", title.id);

    const note = document.createElement("p");
    note.className = "zc-muted";
    note.textContent =
      "This change needs a current code from your authenticator app. The code is used once, never stored.";

    const field = document.createElement("div");
    field.className = "zc-field";
    const label = document.createElement("label");
    label.className = "zc-label";
    label.htmlFor = "zc-stepup-dialog-code";
    label.textContent = "Current authentication code";
    const input = document.createElement("input");
    input.className = "zc-input";
    input.id = "zc-stepup-dialog-code";
    input.type = "text";
    input.autocomplete = "one-time-code";
    input.inputMode = "numeric";
    input.pattern = "[0-9 ]*";
    field.append(label, input);

    const alert = document.createElement("div");
    alert.className = "zc-alert zc-alert--error";
    alert.setAttribute("role", "alert");
    alert.hidden = true;

    const actions = document.createElement("div");
    actions.className = "zc-dialog__actions";
    const confirm = document.createElement("button");
    confirm.type = "button";
    confirm.className = "zc-button zc-button--primary";
    confirm.textContent = "Confirm and continue";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "zc-button zc-button--quiet";
    cancel.textContent = "Cancel";
    actions.append(confirm, cancel);

    element.append(title, note, field, alert, actions);
    document.body.append(element);

    confirm.addEventListener("click", () => {
      void submitCode();
    });
    cancel.addEventListener("click", () => {
      settle(false);
    });
    element.addEventListener("cancel", (event) => {
      event.preventDefault();
      settle(false);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        void submitCode();
      }
    });

    dialog = element;
    codeInput = input;
    notice = alert;
    confirmButton = confirm;
  }

  function requestCode(): Promise<boolean> {
    if (typeof stepUpUrl !== "string") {
      return Promise.resolve(false);
    }
    if (pending !== null) {
      return pending;
    }
    build();
    if (dialog === null || codeInput === null) {
      return Promise.resolve(false);
    }
    setNotice("");
    codeInput.value = "";
    const promise = new Promise<boolean>((resolve) => {
      resolveConfirmation = resolve;
    });
    pending = promise;
    dialog.showModal();
    codeInput.focus();
    return promise;
  }

  async function sensitiveFetch(url: string, options: ApiOptions = {}): Promise<ApiResult> {
    const first = await apiFetch(url, options);
    if (errorCode(first.data) !== "step_up_required") {
      return first;
    }
    if (!(await requestCode())) {
      return first;
    }
    // The identical request is replayed: same method, same body, same multipart file. No client state
    // is trusted and the server re-runs every authorization layer on the retry.
    return apiFetch(url, options);
  }

  return { sensitiveFetch };
}
