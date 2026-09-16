// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The owner-invitation claim journey (ADR-0025).
 *
 * The invitation link is exchanged server-side for the purpose-limited bootstrap cookie and the page
 * then redirects to a clean URL; this module drives the remaining steps from the bootstrap's own status
 * endpoint. It never holds the invitation or challenge secret, never writes one to storage, and never
 * treats the bootstrap as authority - the API refuses every step that is not earned and never turns
 * this context into a principal, a membership or a tenant session.
 */
import { clearAlert, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { claimPanel, claimStatusFromApi, emptyProgress, } from "./claim-model.js";
function failureMessage(result) {
    if (result.status === 429) {
        return "Too many attempts. Please wait a moment and try again.";
    }
    if (result.status === 401 || result.status === 404 || result.status === 409) {
        return "That step is not available right now. Reload the page to see the current state.";
    }
    return "We could not complete that step. Please try again.";
}
function stringField(data, key) {
    if (data === null || typeof data !== "object") {
        return "";
    }
    const value = data[key];
    return typeof value === "string" ? value : "";
}
function setBusy(button, busy, idle) {
    if (button === null) {
        return;
    }
    button.disabled = busy;
    button.textContent = busy ? "Working…" : idle;
}
export function initClaim(config) {
    const found = document.querySelector("[data-claim]");
    const configuredStatus = config.claimStatusUrl;
    if (found === null || typeof configuredStatus !== "string") {
        return;
    }
    const root = found;
    const statusUrl = configuredStatus;
    const alertBox = document.getElementById("zc-claim-alert");
    const progress = emptyProgress();
    const sections = Array.from(root.querySelectorAll("[data-claim-panel]"));
    const secretBox = root.querySelector("[data-claim-secret]");
    const otpauthBox = root.querySelector("[data-claim-otpauth]");
    const schoolName = root.querySelector("[data-claim-school]");
    let status = null;
    let active = root.getAttribute("data-claim-active") === "true";
    function clearEnrollmentMaterial() {
        if (secretBox !== null) {
            secretBox.textContent = "";
        }
        if (otpauthBox !== null) {
            otpauthBox.textContent = "";
        }
    }
    function show(panel) {
        if (panel !== "enroll") {
            clearEnrollmentMaterial();
        }
        for (const section of sections) {
            section.hidden = section.getAttribute("data-claim-panel") !== panel;
        }
    }
    function hideAllExcept(panel) {
        clearEnrollmentMaterial();
        for (const section of sections) {
            section.hidden = section.getAttribute("data-claim-panel") !== panel;
        }
    }
    function render() {
        if (!active || status === null) {
            hideAllExcept("invalid");
            return;
        }
        show(claimPanel(status, progress));
    }
    async function refreshStatus() {
        let result;
        try {
            result = await apiFetch(statusUrl);
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            return;
        }
        const parsed = result.ok ? claimStatusFromApi(result.data) : null;
        if (parsed === null) {
            active = false;
            status = null;
            render();
            return;
        }
        status = parsed;
        active = true;
        if (schoolName !== null && parsed.schoolName !== "") {
            schoolName.textContent = parsed.schoolName;
        }
        render();
    }
    function guard(button, idle, action) {
        if (button === null) {
            return;
        }
        button.addEventListener("click", () => {
            void (async () => {
                clearAlert(alertBox);
                setBusy(button, true, idle);
                try {
                    await action();
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(button, false, idle);
                }
            })();
        });
    }
    function submit(form, idle, action) {
        if (form === null) {
            return;
        }
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const button = form.querySelector("button[type=submit]");
                setBusy(button, true, idle);
                try {
                    await action(form);
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(button, false, idle);
                }
            })();
        });
    }
    guard(root.querySelector("[data-claim-send-challenge]"), "Send confirmation email", async () => {
        const result = await apiFetch(config.claimEmailChallengeUrl ?? "", { method: "POST" });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        const note = root.querySelector("[data-claim-challenge-status]");
        if (note !== null) {
            note.textContent =
                "Check the invited address for a one-time confirmation link, then return to this page.";
            note.hidden = false;
        }
    });
    for (const button of Array.from(root.querySelectorAll("[data-claim-choose]"))) {
        button.addEventListener("click", () => {
            progress.branch = button.getAttribute("data-claim-choose") === "existing" ? "existing" : "new";
            clearAlert(alertBox);
            render();
        });
    }
    submit(root.querySelector("[data-claim-account-form]"), "Create account", async (form) => {
        const passwordInput = form.querySelector("#zc-claim-password");
        const password = passwordInput === null ? "" : passwordInput.value;
        if (password === "") {
            setAlert(alertBox, "Choose a password to continue.", "error");
            passwordInput?.focus();
            return;
        }
        const result = await apiFetch(config.claimAccountUrl ?? "", {
            method: "POST",
            body: { password },
        });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        if (passwordInput !== null) {
            passwordInput.value = "";
        }
        if (secretBox !== null) {
            secretBox.textContent = stringField(result.data, "secret");
        }
        if (otpauthBox !== null) {
            otpauthBox.textContent = stringField(result.data, "otpauth_uri");
        }
        progress.justEnrolled = true;
        await refreshStatus();
    });
    submit(root.querySelector("[data-claim-existing-form]"), "Continue", async (form) => {
        const emailInput = form.querySelector("#zc-claim-email");
        const passwordInput = form.querySelector("#zc-claim-existing-password");
        const email = emailInput === null ? "" : emailInput.value.trim();
        const password = passwordInput === null ? "" : passwordInput.value;
        if (email === "" || password === "") {
            setAlert(alertBox, "Enter your email address and password.", "error");
            (email === "" ? emailInput : passwordInput)?.focus();
            return;
        }
        progress.branch = "existing";
        const result = await apiFetch(config.claimAuthenticateUrl ?? "", {
            method: "POST",
            body: { email, password },
        });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        if (passwordInput !== null) {
            passwordInput.value = "";
        }
        await refreshStatus();
    });
    submit(root.querySelector("[data-claim-enroll-form]"), "Activate", async (form) => {
        const codeInput = form.querySelector("#zc-claim-enroll-code");
        const code = codeInput === null ? "" : codeInput.value.trim();
        if (code === "") {
            setAlert(alertBox, "Enter the code from your authenticator app.", "error");
            codeInput?.focus();
            return;
        }
        const result = await apiFetch(config.claimAccountMfaUrl ?? "", {
            method: "POST",
            body: { code },
        });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        if (codeInput !== null) {
            codeInput.value = "";
        }
        await refreshStatus();
    });
    submit(root.querySelector("[data-claim-mfa-form]"), "Continue", async (form) => {
        const codeInput = form.querySelector("#zc-claim-mfa-code");
        const recoveryInput = form.querySelector("#zc-claim-recovery-code");
        const code = codeInput === null ? "" : codeInput.value.trim();
        const recovery = recoveryInput === null ? "" : recoveryInput.value.trim();
        if (code === "" && recovery === "") {
            setAlert(alertBox, "Enter an authentication code or a recovery code.", "error");
            codeInput?.focus();
            return;
        }
        const result = await apiFetch(config.claimMfaUrl ?? "", {
            method: "POST",
            body: { code, recovery_code: recovery },
        });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        if (codeInput !== null) {
            codeInput.value = "";
        }
        if (recoveryInput !== null) {
            recoveryInput.value = "";
        }
        await refreshStatus();
    });
    guard(root.querySelector("[data-claim-accept-submit]"), "Accept and set up the school", async () => {
        const result = await apiFetch(config.claimAcceptUrl ?? "", { method: "POST" });
        if (!result.ok) {
            setAlert(alertBox, failureMessage(result), "error");
            return;
        }
        progress.accepted = true;
        render();
    });
    if (active) {
        void refreshStatus();
    }
    else {
        hideAllExcept("invalid");
    }
}
