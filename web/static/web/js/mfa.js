// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { clearAlert, clearChildren, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { mutationFailureMessage } from "./errors.js";
/**
 * The two-factor lifecycle for the signed-in shell: confirm recent authentication, enrol and activate
 * an authenticator, issue one-time recovery codes and remove the factor. Every state change is a POST
 * the API re-authorizes against the session and the factor. The provisioning secret is shown once and
 * is never persisted; a server value is written only with textContent.
 */
function redirectIfSignedOut(result, config) {
    // A missing, revoked or host-mismatched session fails the API as 401/404. A 403 is a step-up or
    // re-authentication requirement, which this card handles in place rather than by redirecting.
    if (result.status === 401 || result.status === 404) {
        window.location.assign(config.loginPath ?? "/");
        return true;
    }
    return false;
}
function renderRecoveryCodes(container, codes) {
    if (container === null) {
        return;
    }
    clearChildren(container);
    const list = Array.isArray(codes) ? codes : [];
    list.forEach((value) => {
        const item = document.createElement("li");
        item.className = "zc-tag";
        item.textContent = String(value);
        container.appendChild(item);
    });
    container.hidden = list.length === 0;
}
export function initSecurityCard(config, context) {
    const card = document.querySelector("[data-security-card]");
    if (card === null) {
        return;
    }
    const alertBox = document.getElementById("zc-security-alert");
    const statusLine = card.querySelector("[data-mfa-status]");
    const stepUpCode = card.querySelector("#zc-stepup-code");
    const stepUpButton = card.querySelector("[data-step-up-submit]");
    const passwordInput = card.querySelector("#zc-mfa-password");
    const passwordField = card.querySelector("[data-mfa-password-field]");
    const enrollButton = card.querySelector("[data-mfa-enroll]");
    const provisioning = card.querySelector("[data-mfa-provisioning]");
    const secretOutput = card.querySelector("[data-mfa-secret]");
    const verifyCode = card.querySelector("#zc-mfa-verify-code");
    const verifyButton = card.querySelector("[data-mfa-verify]");
    const recoveryButton = card.querySelector("[data-mfa-recovery]");
    const removeButton = card.querySelector("[data-mfa-remove]");
    const recoveryList = card.querySelector("[data-recovery-codes]");
    const recoveryNote = card.querySelector("[data-recovery-note]");
    if (config.plane === "platform" && passwordField !== null) {
        passwordField.hidden = true;
    }
    function showStatus() {
        if (statusLine === null) {
            return;
        }
        const session = context.session ?? {};
        statusLine.textContent = session.mfa_satisfied
            ? "A two-factor code was verified for this session."
            : "This session has not verified a two-factor code.";
    }
    showStatus();
    async function send(button, url, body, onSuccess, fallback) {
        clearAlert(alertBox);
        if (button !== null) {
            button.disabled = true;
        }
        try {
            const result = await apiFetch(url, body === null ? { method: "POST" } : { method: "POST", body });
            if (result.ok) {
                onSuccess(result);
                return;
            }
            if (redirectIfSignedOut(result, config)) {
                return;
            }
            setAlert(alertBox, mutationFailureMessage(result.status, result.data, fallback), "error");
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Try again.", "error");
        }
        finally {
            if (button !== null) {
                button.disabled = false;
            }
        }
    }
    if (stepUpButton !== null && typeof config.stepUpUrl === "string") {
        const stepUpUrl = config.stepUpUrl;
        stepUpButton.addEventListener("click", () => {
            const code = stepUpCode === null ? "" : stepUpCode.value.trim();
            if (code === "") {
                setAlert(alertBox, "Enter the current code from your authenticator app.", "error");
                if (stepUpCode !== null) {
                    stepUpCode.focus();
                }
                return;
            }
            void send(stepUpButton, stepUpUrl, { code }, () => {
                if (stepUpCode !== null) {
                    stepUpCode.value = "";
                }
                setAlert(alertBox, "Recent authentication confirmed.", "info");
                showStatus();
            }, "That code was not accepted.");
        });
    }
    if (enrollButton !== null && typeof config.mfaEnrollUrl === "string") {
        const enrollUrl = config.mfaEnrollUrl;
        enrollButton.addEventListener("click", () => {
            const body = {};
            if (config.plane !== "platform") {
                const password = passwordInput === null ? "" : passwordInput.value;
                if (password === "") {
                    setAlert(alertBox, "Confirm your password to set up two-factor.", "error");
                    if (passwordInput !== null) {
                        passwordInput.focus();
                    }
                    return;
                }
                body.password = password;
            }
            void send(enrollButton, enrollUrl, body, (result) => {
                const data = result.data !== null && typeof result.data === "object" ? result.data : {};
                const secret = data.secret;
                if (secretOutput !== null) {
                    secretOutput.textContent = typeof secret === "string" ? secret : "";
                }
                if (provisioning !== null) {
                    provisioning.hidden = false;
                }
                if (verifyCode !== null) {
                    verifyCode.value = "";
                    verifyCode.focus();
                }
                if (passwordInput !== null) {
                    passwordInput.value = "";
                }
                setAlert(alertBox, "Add the secret to your authenticator, then activate two-factor.", "info");
            }, "Two-factor enrollment could not be started.");
        });
    }
    if (verifyButton !== null && typeof config.mfaVerifyUrl === "string") {
        const verifyUrl = config.mfaVerifyUrl;
        verifyButton.addEventListener("click", () => {
            const code = verifyCode === null ? "" : verifyCode.value.trim();
            if (code === "") {
                setAlert(alertBox, "Enter a current code to activate two-factor.", "error");
                if (verifyCode !== null) {
                    verifyCode.focus();
                }
                return;
            }
            void send(verifyButton, verifyUrl, { code }, () => {
                if (provisioning !== null) {
                    provisioning.hidden = true;
                }
                if (secretOutput !== null) {
                    secretOutput.textContent = "";
                }
                if (verifyCode !== null) {
                    verifyCode.value = "";
                }
                setAlert(alertBox, "Two-factor authentication is now active.", "info");
            }, "That code was not accepted.");
        });
    }
    if (recoveryButton !== null && typeof config.mfaRecoveryUrl === "string") {
        const recoveryUrl = config.mfaRecoveryUrl;
        recoveryButton.addEventListener("click", () => {
            void send(recoveryButton, recoveryUrl, null, (result) => {
                const data = result.data !== null && typeof result.data === "object" ? result.data : {};
                renderRecoveryCodes(recoveryList, data.codes);
                if (recoveryNote !== null) {
                    recoveryNote.hidden = false;
                }
                setAlert(alertBox, "Recovery codes generated. Store them somewhere safe.", "info");
            }, "Recovery codes could not be generated.");
        });
    }
    if (removeButton !== null && typeof config.mfaDisableUrl === "string") {
        const disableUrl = config.mfaDisableUrl;
        removeButton.addEventListener("click", () => {
            void send(removeButton, disableUrl, null, () => {
                setAlert(alertBox, "Two-factor authentication has been removed.", "info");
                showStatus();
            }, "Two-factor could not be removed.");
        });
    }
    initPasswordChange(config);
}
/**
 * The caller's own password change. The server re-proves the current password, applies the configured
 * password policy and revokes the caller's other sessions; this form only carries the three values and
 * never decides whether the change is allowed.
 */
function initPasswordChange(config) {
    const form = document.querySelector("[data-password-change-form]");
    if (form === null || typeof config.passwordChangeUrl !== "string") {
        return;
    }
    const url = config.passwordChangeUrl;
    const alertBox = document.getElementById("zc-password-alert");
    const current = form.querySelector("#zc-current-password");
    const next = form.querySelector("#zc-new-password");
    const confirm = form.querySelector("#zc-confirm-password");
    const submit = form.querySelector("button[type=submit]");
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        void (async () => {
            clearAlert(alertBox);
            const currentValue = current === null ? "" : current.value;
            const newValue = next === null ? "" : next.value;
            const confirmValue = confirm === null ? "" : confirm.value;
            if (newValue !== confirmValue) {
                setAlert(alertBox, "The new password and its confirmation do not match.", "error");
                if (confirm !== null) {
                    confirm.focus();
                }
                return;
            }
            if (submit !== null) {
                submit.disabled = true;
            }
            try {
                const result = await apiFetch(url, {
                    method: "POST",
                    body: {
                        current_password: currentValue,
                        new_password: newValue,
                        confirm_password: confirmValue,
                    },
                });
                if (result.ok) {
                    if (current !== null) {
                        current.value = "";
                    }
                    if (next !== null) {
                        next.value = "";
                    }
                    if (confirm !== null) {
                        confirm.value = "";
                    }
                    setAlert(alertBox, "Your password has been changed. Your other sessions were signed out.", "info");
                    return;
                }
                if (redirectIfSignedOut(result, config)) {
                    return;
                }
                setAlert(alertBox, mutationFailureMessage(result.status, result.data, "The password could not be changed."), "error");
            }
            catch {
                setAlert(alertBox, "The server could not be reached. Try again.", "error");
            }
            finally {
                if (submit !== null) {
                    submit.disabled = false;
                }
            }
        })();
    });
}
