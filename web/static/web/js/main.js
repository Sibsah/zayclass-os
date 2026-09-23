/*
 * Application shell — progressive enhancement.
 *
 * The server renders the frame; this module only fills it from the API and wires interactions. It
 * holds no authorization logic: hiding a control here is a usability choice and the API enforces
 * every permission independently (AGENTS.md section 6, docs/architecture/05-AUTHORIZATION.md). It
 * never persists a credential — the session token lives only in an HttpOnly cookie the browser sends
 * automatically — and it never writes server data with innerHTML, so a value the server returns
 * cannot become executable markup.
 *
 * This is the compiled entry point. The authoritative sources live under frontend/src and are built
 * with `npm run build`; the files beside this one are the matching compiled modules.
 *
 * @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
 */
import { readBootstrap } from "./bootstrap.js";
import { initAttendance } from "./attendance.js";
import { initClaim } from "./claim.js";
import { setCsrfToken } from "./http.js";
import { initLogin } from "./login.js";
import { initOnboarding } from "./onboarding.js";
import { initShell } from "./shell.js";
import { initStudentCard } from "./student-card.js";
import { registerServiceWorker } from "./service-worker.js";
function main() {
    const config = readBootstrap();
    setCsrfToken(typeof config.csrfToken === "string" ? config.csrfToken : "");
    if (typeof config.loginUrl === "string" && document.querySelector("[data-login-form]") !== null) {
        initLogin(config);
    }
    if (typeof config.meUrl === "string" && document.querySelector("[data-shell]") !== null) {
        void initShell(config);
    }
    if (typeof config.onboardingCompleteUrl === "string" &&
        document.querySelector("[data-onboarding]") !== null) {
        initOnboarding(config);
    }
    if (typeof config.claimStatusUrl === "string" && document.querySelector("[data-claim]") !== null) {
        initClaim(config);
    }
    if (typeof config.studentIdentityUrl === "string" &&
        document.querySelector("[data-student-card-host]") !== null) {
        initStudentCard(config);
    }
    if (typeof config.attendanceUrl === "string" &&
        document.querySelector("[data-attendance-host]") !== null) {
        initAttendance(config);
    }
    if (typeof config.staticUrl === "string") {
        registerServiceWorker(config.staticUrl);
    }
}
main();
