// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { errorCode, stepUpFailureMessage } from "./errors.js";
import { apiFetch } from "./http.js";
export function createSensitiveClient(config) {
    const stepUpUrl = config.stepUpUrl;
    let dialog = null;
    let codeInput = null;
    let notice = null;
    let confirmButton = null;
    let resolveConfirmation = null;
    let pending = null;
    function setNotice(text) {
        if (notice !== null) {
            notice.textContent = text;
            notice.hidden = text === "";
        }
    }
    function settle(confirmed) {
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
    async function submitCode() {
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
        }
        catch {
            setNotice("The server could not be reached. Check your connection and try again.");
        }
        finally {
            confirmButton.disabled = false;
        }
    }
    function build() {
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
    function requestCode() {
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
        const promise = new Promise((resolve) => {
            resolveConfirmation = resolve;
        });
        pending = promise;
        dialog.showModal();
        codeInput.focus();
        return promise;
    }
    async function sensitiveFetch(url, options = {}) {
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
