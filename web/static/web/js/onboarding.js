// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The school onboarding wizard: Activate, School identity, Appearance, Academics, Review, Finish.
 *
 * It is progressive enhancement only. The server renders the frame and every field is functional
 * without this module; the module resolves the school's activation state from the API and moves between
 * steps. It holds no authorization logic - the API is the boundary and decides every permission, the
 * lifecycle transition and the completeness of the data on its own. A hidden or disabled control here
 * is convenience, never a control (AGENTS.md section 6).
 *
 * Privacy rules this module keeps, and the frontend asset checks enforce:
 *   * the activation code is sent once in a POST body, never in a URL, a query string, a log, a cache,
 *     an analytics payload or browser storage, and the input is cleared the moment the request returns;
 *   * the client never re-POSTs a code to discover the state; it reads the durable activation state;
 *   * the two brand colours are chosen independently, are never derived from each other, and are never
 *     rewritten for contrast - a poor combination is reported and kept;
 *   * a logo is only ever sent to the server through the validated multipart upload, never as a JSON
 *     field and never as a storage key: the key is generated server-side and the bytes are re-encoded
 *     there, so a wrong or hostile file cannot reach storage from this page.
 */
import { clearAlert, clearChildren, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { errorCode, onboardingFailureMessage, securityFailureMessage } from "./errors.js";
import { readActivationCode } from "./activation-code.js";
import { channelsFromInputs, fromCanonicalColour, toCanonicalColour, } from "./colour.js";
import { ONBOARDING_STEPS, brandContrastWarning, brandDraftFromApi, brandPayload, emptyBrandDraft, emptyProfileDraft, formatAddress, isOnboardingStep, profileDraftFromApi, profilePayload, stepFromActivationState, stepIndex, validateProfile, } from "./onboarding-model.js";
import { LOGO_MAX_BYTES, LOGO_TYPES, isUploadableAsIs, scaledSize } from "./logo.js";
const PROFILE_FIELDS = [
    { key: "name", input: "name" },
    { key: "mission", input: "mission_statement" },
    { key: "officialEmail", input: "official_email" },
    { key: "officialPhone", input: "official_phone" },
    { key: "officialWebsite", input: "official_website" },
    { key: "addressLine1", input: "address_line_1" },
    { key: "addressLine2", input: "address_line_2" },
    { key: "addressLocality", input: "address_locality" },
    { key: "addressRegion", input: "address_region" },
    { key: "addressPostalCode", input: "address_postal_code" },
    { key: "addressCountryCode", input: "address_country_code" },
];
function asRecordArray(value) {
    return Array.isArray(value) ? value.filter((item) => item !== null && typeof item === "object") : [];
}
function str(record, key) {
    const candidate = record[key];
    return typeof candidate === "string" ? candidate : "";
}
function num(record, key) {
    const candidate = record[key];
    return typeof candidate === "number" ? candidate : 0;
}
function inputByName(root, name) {
    return root.querySelector('[name="' + name + '"]');
}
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
function setBusy(button, busy, idleLabel) {
    if (button === null) {
        return;
    }
    button.disabled = busy;
    button.textContent = busy ? "Working…" : idleLabel;
}
/**
 * Turn a chosen file into an upload the API can accept.
 *
 * A phone photo is far larger than the intake bound, so a decodable image is drawn to a canvas at
 * ``scaledSize`` first. A file the browser cannot decode, or one that still exceeds the byte bound after
 * scaling, is refused here with a plain message rather than sent for the server to reject. The server
 * re-encodes whatever it receives, so this is a convenience, not a security control.
 */
async function prepareLogo(file) {
    if (!LOGO_TYPES.includes(file.type)) {
        throw new Error("unsupported type");
    }
    if (typeof createImageBitmap !== "function") {
        if (isUploadableAsIs(file)) {
            return file;
        }
        throw new Error("cannot decode");
    }
    const bitmap = await createImageBitmap(file);
    try {
        const target = scaledSize(bitmap.width, bitmap.height);
        if (target.width === bitmap.width && target.height === bitmap.height && isUploadableAsIs(file)) {
            return file;
        }
        const canvas = document.createElement("canvas");
        canvas.width = target.width;
        canvas.height = target.height;
        const context = canvas.getContext("2d");
        if (context === null) {
            throw new Error("cannot scale");
        }
        context.drawImage(bitmap, 0, 0, target.width, target.height);
        let blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
        if (blob !== null && blob.size > LOGO_MAX_BYTES) {
            blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
        }
        if (blob === null || blob.size > LOGO_MAX_BYTES) {
            throw new Error("too large");
        }
        const extension = blob.type === "image/jpeg" ? "jpg" : "png";
        return new File([blob], "logo." + extension, { type: blob.type });
    }
    finally {
        bitmap.close();
    }
}
const LOGO_REJECTED_MESSAGE = "Use a PNG, JPEG or WebP image. A large photo is resized automatically; if this one cannot be read, " +
    "choose another image.";
export function initOnboarding(config) {
    const found = document.querySelector("[data-onboarding]");
    const configuredActivation = config.activationUrl;
    if (found === null || typeof configuredActivation !== "string") {
        return;
    }
    const root = found;
    const activationUrl = configuredActivation;
    const profileUrl = config.profileUrl;
    const brandingUrl = config.brandingUrl;
    const brandingLogoUrl = config.brandingLogoUrl;
    const completeUrl = config.onboardingCompleteUrl;
    const academicsOverviewUrl = config.academicsOverviewUrl;
    const academicsSessionsUrl = config.academicsSessionsUrl;
    const academicsTermsUrl = config.academicsTermsUrl;
    const academicsClassesUrl = config.academicsClassesUrl;
    const academicsSubjectsUrl = config.academicsSubjectsUrl;
    const alertBox = document.getElementById("zc-onboarding-alert");
    const loading = root.querySelector("[data-onboarding-loading]");
    const donePanel = root.querySelector("[data-onboarding-done]");
    const doneLink = donePanel === null ? null : donePanel.querySelector("a");
    const finishButton = root.querySelector("[data-finish-submit]");
    const colourWarning = root.querySelector("[data-colour-warning]");
    const previewName = root.querySelector("[data-preview-name]");
    const previewMotto = root.querySelector("[data-preview-motto]");
    const previewPrimary = root.querySelector("[data-preview-primary]");
    const previewSecondary = root.querySelector("[data-preview-secondary]");
    const logoInput = root.querySelector("#zc-brand-logo");
    const logoBox = root.querySelector("[data-logo-box]");
    const logoPreview = root.querySelector("[data-logo-preview]");
    const logoRemove = root.querySelector("[data-logo-remove]");
    const logoStatus = root.querySelector("[data-logo-status]");
    const stepUpUrl = config.stepUpUrl;
    const stepUpPanel = root.querySelector("[data-stepup-panel]");
    const stepUpCode = root.querySelector("#zc-stepup-code");
    const stepUpSubmit = root.querySelector("[data-stepup-submit]");
    const stepUpCancel = root.querySelector("[data-stepup-cancel]");
    const sections = new Map();
    for (const definition of ONBOARDING_STEPS) {
        const section = root.querySelector('[data-step="' + definition.key + '"]');
        if (section !== null) {
            sections.set(definition.key, section);
        }
    }
    const indicators = Array.from(root.querySelectorAll("[data-step-indicator]"));
    const colourControls = {
        primary: {
            picker: root.querySelector("#zc-primary-picker"),
            red: root.querySelector("#zc-primary-r"),
            green: root.querySelector("#zc-primary-g"),
            blue: root.querySelector("#zc-primary-b"),
            swatch: root.querySelector("[data-primary-swatch]"),
        },
        secondary: {
            picker: root.querySelector("#zc-secondary-picker"),
            red: root.querySelector("#zc-secondary-r"),
            green: root.querySelector("#zc-secondary-g"),
            blue: root.querySelector("#zc-secondary-b"),
            swatch: root.querySelector("[data-secondary-swatch]"),
        },
    };
    let profile = emptyProfileDraft();
    let brand = emptyBrandDraft();
    let logoNonce = 0;
    let sessions = [];
    let terms = [];
    let classes = [];
    let arms = [];
    let subjects = [];
    function sessionExpired() {
        window.location.assign(config.loginPath ?? "/login");
    }
    // Step-up ----------------------------------------------------------------------------------------
    //
    // Every write in this wizard changes school configuration, and the permission matrix marks those
    // operations [U]: a current authenticator code must confirm them. Sign-in is not step-up, so the
    // first sensitive save is denied until the code is confirmed here, and the server's uniform denial
    // gives no reason to branch on. The panel is the confirmation the wizard was missing; the API still
    // decides every permission and lifecycle rule on its own.
    let resolveStepUp = null;
    function settleStepUp(confirmed) {
        if (resolveStepUp !== null) {
            const resolve = resolveStepUp;
            resolveStepUp = null;
            resolve(confirmed);
        }
    }
    function requestStepUp() {
        if (stepUpPanel === null || stepUpCode === null || typeof stepUpUrl !== "string") {
            return Promise.resolve(false);
        }
        stepUpPanel.hidden = false;
        stepUpCode.value = "";
        stepUpCode.focus();
        return new Promise((resolve) => {
            resolveStepUp = resolve;
        });
    }
    /** Run a sensitive write, confirming a current code once if the server demands fresh auth. */
    async function sensitiveFetch(url, options = {}) {
        const first = await apiFetch(url, options);
        if (errorCode(first.data) !== "step_up_required" || typeof stepUpUrl !== "string") {
            return first;
        }
        if (!(await requestStepUp())) {
            return first;
        }
        return apiFetch(url, options);
    }
    /**
     * Copy for a failed sensitive write. A still-missing confirmation is not a permission denial, so it
     * reads as the accepted step-up instruction rather than "you do not have access".
     */
    function saveFailureMessage(result) {
        if (errorCode(result.data) === "step_up_required") {
            return "Confirm a current authentication code first, then try again.";
        }
        return onboardingFailureMessage(result.status, result.retryAfter);
    }
    if (stepUpSubmit !== null && typeof stepUpUrl === "string") {
        stepUpSubmit.addEventListener("click", () => {
            void (async () => {
                const code = stepUpCode === null ? "" : stepUpCode.value.trim();
                if (code === "") {
                    setAlert(alertBox, "Enter the current code from your authenticator app.", "error");
                    stepUpCode?.focus();
                    return;
                }
                setBusy(stepUpSubmit, true, "Confirm and continue");
                try {
                    const result = await apiFetch(stepUpUrl, { method: "POST", body: { code } });
                    if (result.ok) {
                        if (stepUpCode !== null) {
                            stepUpCode.value = "";
                        }
                        if (stepUpPanel !== null) {
                            stepUpPanel.hidden = true;
                        }
                        clearAlert(alertBox);
                        settleStepUp(true);
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    setAlert(alertBox, securityFailureMessage(result.status, errorCode(result.data), "That code was not accepted."), "error");
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(stepUpSubmit, false, "Confirm and continue");
                }
            })();
        });
    }
    if (stepUpCancel !== null) {
        stepUpCancel.addEventListener("click", () => {
            if (stepUpPanel !== null) {
                stepUpPanel.hidden = true;
            }
            clearAlert(alertBox);
            settleStepUp(false);
        });
    }
    function renderPreview() {
        if (previewName !== null) {
            previewName.textContent = profile.name.trim() || "Your school";
        }
        if (previewMotto !== null) {
            previewMotto.textContent = brand.motto.trim() || "Your school motto";
        }
        if (previewPrimary !== null) {
            previewPrimary.style.backgroundColor = toCanonicalColour(brand.primary);
        }
        if (previewSecondary !== null) {
            previewSecondary.style.backgroundColor = toCanonicalColour(brand.secondary);
        }
    }
    function renderColourWarning() {
        if (colourWarning === null) {
            return;
        }
        const message = brandContrastWarning(brand);
        colourWarning.textContent = message;
        colourWarning.hidden = message === "";
    }
    function setLogoStatus(message) {
        if (logoStatus === null) {
            return;
        }
        logoStatus.textContent = message;
        logoStatus.hidden = message === "";
    }
    function renderLogo() {
        const hasLogo = brand.logoUrl !== "";
        if (logoBox !== null) {
            logoBox.hidden = !hasLogo;
        }
        if (logoPreview !== null) {
            if (hasLogo) {
                // A fresh nonce defeats the public, per-origin cache so a replaced or removed logo is not shown
                // from a stale entry after the upload.
                logoPreview.src = brand.logoUrl + "?v=" + String(logoNonce);
                logoPreview.hidden = false;
            }
            else {
                logoPreview.removeAttribute("src");
                logoPreview.hidden = true;
            }
        }
        if (logoRemove !== null) {
            logoRemove.hidden = !hasLogo;
        }
    }
    function applyChannels(role, channels) {
        const controls = colourControls[role];
        const canonical = toCanonicalColour(channels);
        if (controls.picker !== null) {
            controls.picker.value = canonical;
        }
        if (controls.red !== null) {
            controls.red.value = String(channels.r);
        }
        if (controls.green !== null) {
            controls.green.value = String(channels.g);
        }
        if (controls.blue !== null) {
            controls.blue.value = String(channels.b);
        }
        if (controls.swatch !== null) {
            controls.swatch.style.backgroundColor = canonical;
        }
    }
    function storeChannels(role, channels) {
        if (role === "primary") {
            brand.primary = channels;
        }
        else {
            brand.secondary = channels;
        }
    }
    function renderProfileFields() {
        for (const field of PROFILE_FIELDS) {
            const input = inputByName(root, field.input);
            if (input !== null) {
                input.value = profile[field.key];
            }
        }
        renderPreview();
    }
    function readProfileForm() {
        const draft = emptyProfileDraft();
        for (const field of PROFILE_FIELDS) {
            const input = inputByName(root, field.input);
            draft[field.key] = input === null ? "" : input.value;
        }
        return draft;
    }
    function renderBrandFields() {
        const motto = root.querySelector("#zc-brand-motto");
        if (motto !== null) {
            motto.value = brand.motto;
        }
        applyChannels("primary", brand.primary);
        applyChannels("secondary", brand.secondary);
        renderPreview();
        renderColourWarning();
        renderLogo();
    }
    function renderReview() {
        setReviewText("[data-review-name]", profile.name.trim() || "Not provided");
        setReviewText("[data-review-mission]", profile.mission.trim() || "Not provided");
        setReviewText("[data-review-email]", profile.officialEmail.trim() || "Not provided");
        setReviewText("[data-review-phone]", profile.officialPhone.trim() || "Not provided");
        setReviewText("[data-review-website]", profile.officialWebsite.trim() || "Not provided");
        setReviewText("[data-review-address]", formatAddress(profile));
        const motto = root.querySelector("[data-review-motto]");
        if (motto !== null) {
            motto.textContent = brand.motto.trim() || "Not provided";
        }
        const current = currentSession();
        setReviewText("[data-review-session]", current === null ? "Not set up" : current.name);
        setReviewText("[data-review-terms]", terms.length === 0 ? "Not set up" : terms.map((term) => term.name).join(", "));
        setReviewText("[data-review-classes]", classes.length === 0 ? "Not set up" : classes.map((item) => item.name).join(", "));
        setReviewText("[data-review-arms]", arms.length === 0 ? "None" : arms.map((item) => item.name).join(", "));
        setReviewText("[data-review-subjects]", subjects.length === 0
            ? "Not set up"
            : subjects.map((item) => item.name + " (" + item.code + ")").join(", "));
        const logoImage = root.querySelector("[data-review-logo]");
        const logoText = root.querySelector("[data-review-logo-text]");
        if (logoImage !== null && logoText !== null) {
            if (brand.logoUrl !== "") {
                logoImage.src = brand.logoUrl + "?v=" + String(logoNonce);
                logoImage.hidden = false;
                logoText.textContent = "Provided";
            }
            else {
                logoImage.removeAttribute("src");
                logoImage.hidden = true;
                logoText.textContent = "Not provided";
            }
        }
        const primaryText = root.querySelector("[data-review-primary-text]");
        if (primaryText !== null) {
            primaryText.textContent = toCanonicalColour(brand.primary);
        }
        const secondaryText = root.querySelector("[data-review-secondary-text]");
        if (secondaryText !== null) {
            secondaryText.textContent = toCanonicalColour(brand.secondary);
        }
        const primarySwatch = root.querySelector("[data-review-primary-swatch]");
        if (primarySwatch !== null) {
            primarySwatch.style.backgroundColor = toCanonicalColour(brand.primary);
        }
        const secondarySwatch = root.querySelector("[data-review-secondary-swatch]");
        if (secondarySwatch !== null) {
            secondarySwatch.style.backgroundColor = toCanonicalColour(brand.secondary);
        }
    }
    function setReviewText(selector, value) {
        const element = root.querySelector(selector);
        if (element !== null) {
            element.textContent = value;
        }
    }
    function showStep(step, moveFocus) {
        for (const [key, section] of sections) {
            section.hidden = key !== step;
        }
        const currentIndex = stepIndex(step);
        for (const indicator of indicators) {
            const key = indicator.getAttribute("data-step-indicator");
            const index = key !== null && isOnboardingStep(key) ? stepIndex(key) : -1;
            indicator.classList.toggle("zc-steps__item--current", index === currentIndex);
            indicator.classList.toggle("zc-steps__item--done", index >= 0 && index < currentIndex);
            if (index === currentIndex) {
                indicator.setAttribute("aria-current", "step");
            }
            else {
                indicator.removeAttribute("aria-current");
            }
        }
        if (loading !== null) {
            loading.hidden = true;
        }
        if (moveFocus) {
            const section = sections.get(step);
            const heading = section === undefined ? null : section.querySelector("h2");
            heading?.focus();
        }
    }
    function revealDone() {
        if (donePanel !== null) {
            donePanel.hidden = false;
            donePanel.focus();
        }
        if (finishButton !== null) {
            finishButton.hidden = true;
        }
    }
    async function getActivationState() {
        const result = await apiFetch(activationUrl);
        if (!result.ok || result.data === null || typeof result.data !== "object") {
            return null;
        }
        return result.data;
    }
    async function load() {
        try {
            const [activation, profileResult, brandResult] = await Promise.all([
                apiFetch(activationUrl),
                typeof profileUrl === "string" ? apiFetch(profileUrl) : Promise.resolve(null),
                typeof brandingUrl === "string" ? apiFetch(brandingUrl) : Promise.resolve(null),
            ]);
            if (activation.status === 401 || activation.status === 404) {
                sessionExpired();
                return;
            }
            if (profileResult !== null &&
                profileResult.ok &&
                profileResult.data !== null &&
                typeof profileResult.data === "object") {
                profile = profileDraftFromApi(profileResult.data.school);
            }
            if (brandResult !== null &&
                brandResult.ok &&
                brandResult.data !== null &&
                typeof brandResult.data === "object") {
                brand = brandDraftFromApi(brandResult.data.brand);
            }
            renderProfileFields();
            renderBrandFields();
            void loadAcademics();
            if (!activation.ok || activation.data === null || typeof activation.data !== "object") {
                setAlert(alertBox, onboardingFailureMessage(activation.status, activation.retryAfter), "error");
                showStep("activate", false);
                return;
            }
            const state = activation.data;
            if (state.active === true) {
                showStep("finish", false);
                revealDone();
                return;
            }
            showStep(stepFromActivationState(state), false);
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and refresh the page.", "error");
            if (loading !== null) {
                loading.hidden = true;
            }
            showStep("activate", false);
        }
    }
    // Activate --------------------------------------------------------------------------------------
    const activationForm = root.querySelector("[data-activation-form]");
    if (activationForm !== null) {
        const input = activationForm.querySelector("#zc-activation-code");
        const submit = activationForm.querySelector("[data-activation-submit]");
        activationForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const parsed = readActivationCode(input === null ? "" : input.value);
                if (!parsed.valid) {
                    markInvalid(input, true);
                    setAlert(alertBox, "Enter the 20-character activation code from your welcome letter. It is five groups of four letters and numbers.", "error");
                    input?.focus();
                    return;
                }
                setBusy(submit, true, "Activate school");
                const code = parsed.cleaned;
                try {
                    const result = await sensitiveFetch(activationUrl, { method: "POST", body: { code } });
                    // The plaintext is cleared as soon as the request returns, on success or failure, and the
                    // local never leaves this handler.
                    if (input !== null) {
                        input.value = "";
                    }
                    markInvalid(input, false);
                    if (result.ok) {
                        await load();
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        // 404 is the uniform refusal for a bad code, so it is copy, not a redirect.
                        setAlert(alertBox, saveFailureMessage(result), "error");
                        return;
                    }
                    setAlert(alertBox, saveFailureMessage(result), "error");
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(submit, false, "Activate school");
                }
            })();
        });
        if (input !== null) {
            input.addEventListener("input", () => {
                markInvalid(input, false);
                clearAlert(alertBox);
            });
        }
    }
    // School information ----------------------------------------------------------------------------
    const profileForm = root.querySelector("[data-profile-form]");
    if (profileForm !== null) {
        const submit = profileForm.querySelector("[data-profile-submit]");
        profileForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const draft = readProfileForm();
                const errors = validateProfile(draft);
                if (Object.keys(errors).length > 0) {
                    for (const field of PROFILE_FIELDS) {
                        markInvalid(inputByName(root, field.input), errors[field.key] !== undefined);
                    }
                    const first = PROFILE_FIELDS.find((field) => errors[field.key] !== undefined);
                    if (first !== undefined) {
                        setAlert(alertBox, errors[first.key] ?? "Check the details you entered.", "error");
                        inputByName(root, first.input)?.focus();
                    }
                    return;
                }
                profile = draft;
                if (typeof profileUrl !== "string") {
                    showStep("appearance", true);
                    return;
                }
                setBusy(submit, true, "Save and continue");
                try {
                    const result = await sensitiveFetch(profileUrl, { method: "PATCH", body: profilePayload(draft) });
                    if (result.ok) {
                        if (result.data !== null && typeof result.data === "object") {
                            profile = profileDraftFromApi(result.data);
                        }
                        showStep("appearance", true);
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    setAlert(alertBox, saveFailureMessage(result), "error");
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(submit, false, "Save and continue");
                }
            })();
        });
    }
    // Branding --------------------------------------------------------------------------------------
    function readChannels(role) {
        const controls = colourControls[role];
        return channelsFromInputs(controls.red === null ? "" : controls.red.value, controls.green === null ? "" : controls.green.value, controls.blue === null ? "" : controls.blue.value);
    }
    for (const role of ["primary", "secondary"]) {
        const controls = colourControls[role];
        const roleChannels = (value) => {
            const channels = fromCanonicalColour(value);
            if (channels === null) {
                return;
            }
            storeChannels(role, channels);
            applyChannels(role, channels);
            renderPreview();
            renderColourWarning();
        };
        const onPicker = () => {
            if (controls.picker !== null) {
                roleChannels(controls.picker.value);
            }
        };
        // `input` fires continuously while the native picker moves; `change` is the commit signal some
        // mobile browsers send when the dialog closes, so binding both keeps the preview in step on a phone.
        controls.picker?.addEventListener("input", onPicker);
        controls.picker?.addEventListener("change", onPicker);
        for (const channel of [controls.red, controls.green, controls.blue]) {
            if (channel === null) {
                continue;
            }
            channel.addEventListener("input", () => {
                const channels = readChannels(role);
                if (channels !== null) {
                    storeChannels(role, channels);
                    applyChannels(role, channels);
                    renderPreview();
                    renderColourWarning();
                }
                markInvalid(controls.red, channels === null);
                markInvalid(controls.green, channels === null);
                markInvalid(controls.blue, channels === null);
            });
        }
    }
    const mottoInput = root.querySelector("#zc-brand-motto");
    if (mottoInput !== null) {
        mottoInput.addEventListener("input", () => {
            brand.motto = mottoInput.value;
            renderPreview();
        });
    }
    if (logoInput !== null && typeof brandingLogoUrl === "string") {
        const logoUploadUrl = brandingLogoUrl;
        logoInput.addEventListener("change", () => {
            const file = logoInput.files === null ? null : (logoInput.files[0] ?? null);
            if (file === null) {
                return;
            }
            void (async () => {
                clearAlert(alertBox);
                setLogoStatus("Preparing…");
                logoInput.disabled = true;
                let upload;
                try {
                    upload = await prepareLogo(file);
                }
                catch {
                    setLogoStatus("");
                    setAlert(alertBox, LOGO_REJECTED_MESSAGE, "error");
                    logoInput.disabled = false;
                    logoInput.value = "";
                    return;
                }
                setLogoStatus("Uploading…");
                const form = new FormData();
                form.append("logo", upload, upload.name);
                try {
                    const result = await sensitiveFetch(logoUploadUrl, { method: "POST", formData: form });
                    if (result.ok && result.data !== null && typeof result.data === "object") {
                        brand = brandDraftFromApi(result.data);
                        logoNonce += 1;
                        renderLogo();
                        renderReview();
                        setLogoStatus("Logo saved.");
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    setLogoStatus("");
                    // The logo route's only 409 is an image the server refused; it is not a stale step state.
                    setAlert(alertBox, result.status === 409 ? LOGO_REJECTED_MESSAGE : saveFailureMessage(result), "error");
                }
                catch {
                    setLogoStatus("");
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    logoInput.disabled = false;
                    logoInput.value = "";
                }
            })();
        });
    }
    if (logoRemove !== null && typeof brandingLogoUrl === "string") {
        const logoDeleteUrl = brandingLogoUrl;
        logoRemove.addEventListener("click", () => {
            void (async () => {
                clearAlert(alertBox);
                setLogoStatus("Removing…");
                logoRemove.disabled = true;
                try {
                    const result = await sensitiveFetch(logoDeleteUrl, { method: "DELETE" });
                    if (result.ok) {
                        brand.logoUrl = "";
                        logoNonce += 1;
                        renderLogo();
                        renderReview();
                        setLogoStatus("Logo removed.");
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    setLogoStatus("");
                    setAlert(alertBox, saveFailureMessage(result), "error");
                }
                catch {
                    setLogoStatus("");
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    logoRemove.disabled = false;
                }
            })();
        });
    }
    const brandingForm = root.querySelector("[data-branding-form]");
    if (brandingForm !== null) {
        const submit = brandingForm.querySelector("[data-branding-submit]");
        brandingForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const primary = readChannels("primary");
                const secondary = readChannels("secondary");
                if (primary === null || secondary === null) {
                    setAlert(alertBox, "Every colour channel must be a whole number from 0 to 255.", "error");
                    return;
                }
                brand.primary = primary;
                brand.secondary = secondary;
                brand.motto = mottoInput === null ? brand.motto : mottoInput.value;
                if (typeof brandingUrl !== "string") {
                    renderReview();
                    showStep("academics", true);
                    return;
                }
                setBusy(submit, true, "Save and continue");
                try {
                    const result = await sensitiveFetch(brandingUrl, { method: "PUT", body: brandPayload(brand) });
                    if (result.ok) {
                        if (result.data !== null && typeof result.data === "object") {
                            brand = brandDraftFromApi(result.data);
                        }
                        renderReview();
                        showStep("academics", true);
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    setAlert(alertBox, saveFailureMessage(result), "error");
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(submit, false, "Save and continue");
                }
            })();
        });
    }
    // Initial academics -----------------------------------------------------------------------------
    const overviewEndpoint = typeof academicsOverviewUrl === "string" ? academicsOverviewUrl : null;
    const sessionsEndpoint = typeof academicsSessionsUrl === "string" ? academicsSessionsUrl : null;
    const termsEndpoint = typeof academicsTermsUrl === "string" ? academicsTermsUrl : null;
    const classesEndpoint = typeof academicsClassesUrl === "string" ? academicsClassesUrl : null;
    const subjectsEndpoint = typeof academicsSubjectsUrl === "string" ? academicsSubjectsUrl : null;
    const endpoints = overviewEndpoint !== null &&
        sessionsEndpoint !== null &&
        termsEndpoint !== null &&
        classesEndpoint !== null &&
        subjectsEndpoint !== null
        ? {
            overview: overviewEndpoint,
            sessions: sessionsEndpoint,
            terms: termsEndpoint,
            classes: classesEndpoint,
            subjects: subjectsEndpoint,
        }
        : null;
    function currentSession() {
        for (const item of sessions) {
            if (item.is_current) {
                return item;
            }
        }
        return null;
    }
    function renderChips(listSelector, emptySelector, values, empty) {
        const list = root.querySelector(listSelector);
        if (list !== null) {
            clearChildren(list);
            for (const value of values) {
                const item = document.createElement("li");
                item.className = "zc-tag";
                item.textContent = value;
                list.appendChild(item);
            }
        }
        const note = root.querySelector(emptySelector);
        if (note !== null) {
            note.hidden = !empty;
        }
    }
    function renderArmSelect() {
        const select = root.querySelector("[data-arm-class]");
        if (select === null) {
            return;
        }
        clearChildren(select);
        for (const item of classes) {
            const option = document.createElement("option");
            option.value = item.id;
            option.textContent = item.name;
            select.appendChild(option);
        }
        select.disabled = classes.length === 0;
    }
    function renderAcademics() {
        renderChips("[data-academics-sessions]", "[data-academics-sessions-empty]", sessions.map((item) => (item.is_current ? item.name + " (current)" : item.name)), sessions.length === 0);
        renderChips("[data-academics-terms]", "[data-academics-terms-empty]", terms.map((item) => item.name), terms.length === 0);
        renderChips("[data-academics-classes]", "[data-academics-classes-empty]", classes.map((item) => item.name), classes.length === 0);
        renderChips("[data-academics-subjects]", "[data-academics-subjects-empty]", subjects.map((item) => item.name + " (" + item.code + ")"), subjects.length === 0);
        renderArmSelect();
    }
    async function loadAcademics() {
        if (endpoints === null) {
            return;
        }
        try {
            const overview = await apiFetch(endpoints.overview);
            if (overview.status === 401 || overview.status === 404) {
                return;
            }
            if (!overview.ok || overview.data === null || typeof overview.data !== "object") {
                return;
            }
            const data = overview.data;
            sessions = asRecordArray(data.sessions).map((record) => ({
                id: str(record, "id"),
                name: str(record, "name"),
                starts_on: str(record, "starts_on"),
                ends_on: str(record, "ends_on"),
                is_current: record.is_current === true,
            }));
            classes = asRecordArray(data.classes).map((record) => ({
                id: str(record, "id"),
                name: str(record, "name"),
                order_index: num(record, "order_index"),
            }));
            arms = asRecordArray(data.arms).map((record) => ({
                id: str(record, "id"),
                class_id: str(record, "class_id"),
                name: str(record, "name"),
            }));
            subjects = asRecordArray(data.subjects).map((record) => ({
                id: str(record, "id"),
                name: str(record, "name"),
                code: str(record, "code"),
            }));
            terms = [];
            const current = currentSession();
            if (current !== null) {
                const listing = await apiFetch(endpoints.sessions + "/" + current.id + "/terms");
                if (listing.ok && listing.data !== null && typeof listing.data === "object") {
                    const payload = listing.data;
                    terms = asRecordArray(payload.terms).map((record) => ({
                        id: str(record, "id"),
                        name: str(record, "name"),
                        order_index: num(record, "order_index"),
                        starts_on: str(record, "starts_on"),
                        ends_on: str(record, "ends_on"),
                    }));
                }
            }
            renderAcademics();
            renderReview();
        }
        catch {
            // The academics step is a secondary read during setup; a failure here leaves the form usable and
            // the create calls will surface their own errors.
        }
    }
    function inputValue(selector) {
        const element = root.querySelector(selector);
        return element === null ? "" : element.value.trim();
    }
    async function submitAcademics(url, body, button, idleLabel, form) {
        setBusy(button, true, idleLabel);
        try {
            const result = await sensitiveFetch(url, { method: "POST", body });
            if (result.ok) {
                form.reset();
                await loadAcademics();
                return;
            }
            if (result.status === 401 || result.status === 404) {
                sessionExpired();
                return;
            }
            setAlert(alertBox, saveFailureMessage(result), "error");
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
        }
        finally {
            setBusy(button, false, idleLabel);
        }
    }
    const sessionForm = root.querySelector("[data-session-form]");
    if (sessionForm !== null && endpoints !== null) {
        const submit = sessionForm.querySelector("[data-session-submit]");
        sessionForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const name = inputValue("#zc-session-name");
                const startsOn = inputValue("#zc-session-start");
                const endsOn = inputValue("#zc-session-end");
                if (name === "" || startsOn === "" || endsOn === "") {
                    setAlert(alertBox, "Enter the session name and both dates.", "error");
                    return;
                }
                await submitAcademics(endpoints.sessions, { name, starts_on: startsOn, ends_on: endsOn, is_current: true }, submit, "Create session", sessionForm);
            })();
        });
    }
    const termForm = root.querySelector("[data-term-form]");
    if (termForm !== null && endpoints !== null) {
        const submit = termForm.querySelector("[data-term-submit]");
        termForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const current = currentSession();
                if (current === null) {
                    setAlert(alertBox, "Create the current session before adding periods.", "error");
                    return;
                }
                const name = inputValue("#zc-term-name");
                const order = inputValue("#zc-term-order");
                const startsOn = inputValue("#zc-term-start");
                const endsOn = inputValue("#zc-term-end");
                if (name === "" || startsOn === "" || endsOn === "" || order === "") {
                    setAlert(alertBox, "Enter the period name, order and both dates.", "error");
                    return;
                }
                await submitAcademics(endpoints.terms, {
                    session_id: current.id,
                    name,
                    order_index: Number(order),
                    starts_on: startsOn,
                    ends_on: endsOn,
                }, submit, "Add period", termForm);
            })();
        });
    }
    const classForm = root.querySelector("[data-class-form]");
    if (classForm !== null && endpoints !== null) {
        const submit = classForm.querySelector("[data-class-submit]");
        classForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const name = inputValue("#zc-class-name");
                const order = inputValue("#zc-class-order");
                if (name === "" || order === "") {
                    setAlert(alertBox, "Enter the class name and its order.", "error");
                    return;
                }
                await submitAcademics(endpoints.classes, { name, order_index: Number(order) }, submit, "Add class", classForm);
            })();
        });
    }
    const armForm = root.querySelector("[data-arm-form]");
    if (armForm !== null && endpoints !== null) {
        const submit = armForm.querySelector("[data-arm-submit]");
        armForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const select = root.querySelector("[data-arm-class]");
                const classId = select === null ? "" : select.value;
                const name = inputValue("#zc-arm-name");
                if (classId === "" || name === "") {
                    setAlert(alertBox, "Choose a class and enter the arm or stream name.", "error");
                    return;
                }
                await submitAcademics(endpoints.classes + "/" + classId + "/arms", { name }, submit, "Add arm/stream", armForm);
            })();
        });
    }
    const subjectForm = root.querySelector("[data-subject-form]");
    if (subjectForm !== null && endpoints !== null) {
        const submit = subjectForm.querySelector("[data-subject-submit]");
        subjectForm.addEventListener("submit", (event) => {
            event.preventDefault();
            void (async () => {
                clearAlert(alertBox);
                const name = inputValue("#zc-subject-name");
                const code = inputValue("#zc-subject-code");
                if (name === "" || code === "") {
                    setAlert(alertBox, "Enter both the subject name and a short code.", "error");
                    return;
                }
                await submitAcademics(endpoints.subjects, { name, code }, submit, "Add subject", subjectForm);
            })();
        });
    }
    const academicsContinue = root.querySelector("[data-academics-continue]");
    if (academicsContinue !== null) {
        academicsContinue.addEventListener("click", () => {
            clearAlert(alertBox);
            renderReview();
            showStep("review", true);
        });
    }
    // Review navigation and finish ------------------------------------------------------------------
    for (const button of Array.from(root.querySelectorAll("[data-goto]"))) {
        button.addEventListener("click", () => {
            const target = button.getAttribute("data-goto");
            if (target === null || !isOnboardingStep(target)) {
                return;
            }
            clearAlert(alertBox);
            if (target === "review") {
                renderReview();
            }
            showStep(target, true);
        });
    }
    if (finishButton !== null) {
        finishButton.addEventListener("click", () => {
            void (async () => {
                clearAlert(alertBox);
                if (typeof completeUrl !== "string") {
                    return;
                }
                setBusy(finishButton, true, "Finish setup");
                try {
                    const result = await sensitiveFetch(completeUrl, { method: "POST" });
                    if (result.ok) {
                        revealDone();
                        return;
                    }
                    if (result.status === 401 || result.status === 404) {
                        sessionExpired();
                        return;
                    }
                    if (result.status === 409) {
                        // A conflict may simply mean the school already left onboarding. The durable read decides,
                        // never this client and never a rewrite of the response.
                        const state = await getActivationState();
                        if (state !== null && state.active === true) {
                            revealDone();
                            return;
                        }
                    }
                    setAlert(alertBox, saveFailureMessage(result), "error");
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                }
                finally {
                    setBusy(finishButton, false, "Finish setup");
                }
            })();
        });
    }
    if (doneLink !== null) {
        doneLink.addEventListener("click", () => {
            clearAlert(alertBox);
        });
    }
    void load();
}
