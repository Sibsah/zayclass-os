// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
import { clearAlert, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { loginFailureMessage } from "./errors.js";
import { landingPathForActivationState } from "./onboarding-model.js";
/**
 * The sign-in form. The backend answers a wrong password, an unknown account and a missing code with
 * the same uniform failure, so the second-factor field is only offered; the client never claims an
 * account has a factor. The only flow the service implements verifies the code inline at login, so
 * there is no challenge row to poll.
 */
/**
 * Where a successful sign-in lands, resolved from the server's activation state.
 *
 * A school that has not reached Active is sent to the onboarding wizard; everything else goes to the
 * workspace. The read is best-effort: if it fails, the member still reaches the shell, whose every
 * call is independently authorized. This is convenience routing, not an authorization control.
 */
async function landingPath(config) {
    const shellPath = config.shellPath ?? "/";
    if (typeof config.activationUrl !== "string") {
        return shellPath;
    }
    try {
        const state = await apiFetch(config.activationUrl);
        if (!state.ok || state.data === null || typeof state.data !== "object") {
            return shellPath;
        }
        return landingPathForActivationState(state.data, {
            shellPath,
            onboardingPath: config.onboardingPath,
        });
    }
    catch {
        return shellPath;
    }
}
export function initLogin(config) {
    const form = document.querySelector("[data-login-form]");
    if (form === null || typeof config.loginUrl !== "string") {
        return;
    }
    const loginUrl = config.loginUrl;
    const errorBox = document.getElementById("zc-auth-error");
    const submit = form.querySelector("[data-login-submit]");
    const email = form.querySelector("#zc-email");
    const password = form.querySelector("#zc-password");
    const totp = form.querySelector("#zc-totp");
    const mfaPanel = form.querySelector("[data-mfa-panel]");
    const originalLabel = submit === null ? "" : submit.textContent ?? "";
    function markInvalid(input, invalid) {
        if (input === null) {
            return;
        }
        if (invalid) {
            input.setAttribute("aria-invalid", "true");
        }
        else {
            input.removeAttribute("aria-invalid");
        }
    }
    function revealMfa() {
        if (mfaPanel === null) {
            return;
        }
        mfaPanel.hidden = false;
        if (totp !== null) {
            markInvalid(totp, false);
            totp.focus();
        }
    }
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        void (async () => {
            clearAlert(errorBox);
            const emailValue = email === null ? "" : email.value.trim();
            const passwordValue = password === null ? "" : password.value;
            const codeValue = totp === null ? "" : totp.value.trim();
            const missingEmail = emailValue === "";
            const missingPassword = passwordValue === "";
            markInvalid(email, missingEmail);
            markInvalid(password, missingPassword);
            if (missingEmail || missingPassword) {
                setAlert(errorBox, "Enter your email address and password.", "error");
                (missingEmail ? email : password)?.focus();
                return;
            }
            if (submit !== null) {
                submit.disabled = true;
                submit.textContent = "Signing in…";
            }
            try {
                const result = await apiFetch(loginUrl, {
                    method: "POST",
                    body: {
                        email: emailValue,
                        password: passwordValue,
                        totp: codeValue,
                    },
                });
                if (result.ok) {
                    window.location.assign(await landingPath(config));
                    return;
                }
                if (result.status === 401 && codeValue === "") {
                    setAlert(errorBox, "If your account uses two-factor authentication, enter the 6-digit code from your authenticator app and try again.", "error");
                    revealMfa();
                    return;
                }
                if (result.status === 401 && codeValue !== "") {
                    setAlert(errorBox, "That code was not accepted. Check your authenticator and try again.", "error");
                    revealMfa();
                    return;
                }
                setAlert(errorBox, loginFailureMessage(result.status, result.retryAfter), "error");
                if (password !== null) {
                    password.value = "";
                }
                (codeValue !== "" && totp !== null ? totp : password)?.focus();
            }
            catch {
                setAlert(errorBox, "The server could not be reached. Check your connection and try again.", "error");
            }
            finally {
                if (submit !== null) {
                    submit.disabled = false;
                    submit.textContent = originalLabel;
                }
            }
        })();
    });
    [email, password, totp].forEach((input) => {
        if (input !== null) {
            input.addEventListener("input", () => {
                markInvalid(input, false);
                clearAlert(errorBox);
            });
        }
    });
}
