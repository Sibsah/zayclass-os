// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The school onboarding wizard: Activate, School information, Branding, Review, Finish.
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

import { clearAlert, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { onboardingFailureMessage } from "./errors.js";
import { readActivationCode } from "./activation-code.js";
import {
  channelsFromInputs,
  fromCanonicalColour,
  toCanonicalColour,
  type ColourChannels,
} from "./colour.js";
import {
  ONBOARDING_STEPS,
  brandContrastWarning,
  brandDraftFromApi,
  brandPayload,
  emptyBrandDraft,
  emptyProfileDraft,
  isOnboardingStep,
  profileDraftFromApi,
  profilePayload,
  profileReviewRows,
  stepFromActivationState,
  stepIndex,
  validateProfile,
  type ActivationState,
  type BrandDraft,
  type OnboardingStep,
  type ProfileDraft,
  type ProfileErrors,
} from "./onboarding-model.js";
import type { BootstrapConfig } from "./bootstrap.js";

type ColourRole = "primary" | "secondary";

interface ProfileField {
  key: keyof ProfileDraft;
  input: string;
}

const PROFILE_FIELDS: readonly ProfileField[] = [
  { key: "name", input: "name" },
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

interface ColourControls {
  picker: HTMLInputElement | null;
  red: HTMLInputElement | null;
  green: HTMLInputElement | null;
  blue: HTMLInputElement | null;
  swatch: HTMLElement | null;
}

function inputByName(root: ParentNode, name: string): HTMLInputElement | null {
  return root.querySelector<HTMLInputElement>('[name="' + name + '"]');
}

function markInvalid(input: HTMLInputElement | null, invalid: boolean): void {
  if (input === null) {
    return;
  }
  if (invalid) {
    input.setAttribute("aria-invalid", "true");
  } else {
    input.removeAttribute("aria-invalid");
  }
}

function setBusy(button: HTMLButtonElement | null, busy: boolean, idleLabel: string): void {
  if (button === null) {
    return;
  }
  button.disabled = busy;
  button.textContent = busy ? "Working…" : idleLabel;
}

export function initOnboarding(config: BootstrapConfig): void {
  const found = document.querySelector<HTMLElement>("[data-onboarding]");
  const configuredActivation = config.activationUrl;
  if (found === null || typeof configuredActivation !== "string") {
    return;
  }
  const root: HTMLElement = found;
  const activationUrl: string = configuredActivation;
  const profileUrl = config.profileUrl;
  const brandingUrl = config.brandingUrl;
  const brandingLogoUrl = config.brandingLogoUrl;
  const completeUrl = config.onboardingCompleteUrl;

  const alertBox = document.getElementById("zc-onboarding-alert");
  const loading = root.querySelector<HTMLElement>("[data-onboarding-loading]");
  const donePanel = root.querySelector<HTMLElement>("[data-onboarding-done]");
  const doneLink = donePanel === null ? null : donePanel.querySelector<HTMLElement>("a");
  const finishButton = root.querySelector<HTMLButtonElement>("[data-finish-submit]");
  const colourWarning = root.querySelector<HTMLElement>("[data-colour-warning]");
  const previewName = root.querySelector<HTMLElement>("[data-preview-name]");
  const previewMotto = root.querySelector<HTMLElement>("[data-preview-motto]");
  const previewPrimary = root.querySelector<HTMLElement>("[data-preview-primary]");
  const previewSecondary = root.querySelector<HTMLElement>("[data-preview-secondary]");
  const logoInput = root.querySelector<HTMLInputElement>("#zc-brand-logo");
  const logoBox = root.querySelector<HTMLElement>("[data-logo-box]");
  const logoPreview = root.querySelector<HTMLImageElement>("[data-logo-preview]");
  const logoRemove = root.querySelector<HTMLButtonElement>("[data-logo-remove]");
  const logoStatus = root.querySelector<HTMLElement>("[data-logo-status]");

  const sections = new Map<OnboardingStep, HTMLElement>();
  for (const definition of ONBOARDING_STEPS) {
    const section = root.querySelector<HTMLElement>('[data-step="' + definition.key + '"]');
    if (section !== null) {
      sections.set(definition.key, section);
    }
  }
  const indicators = Array.from(root.querySelectorAll<HTMLElement>("[data-step-indicator]"));

  const colourControls: Record<ColourRole, ColourControls> = {
    primary: {
      picker: root.querySelector<HTMLInputElement>("#zc-primary-picker"),
      red: root.querySelector<HTMLInputElement>("#zc-primary-r"),
      green: root.querySelector<HTMLInputElement>("#zc-primary-g"),
      blue: root.querySelector<HTMLInputElement>("#zc-primary-b"),
      swatch: root.querySelector<HTMLElement>("[data-primary-swatch]"),
    },
    secondary: {
      picker: root.querySelector<HTMLInputElement>("#zc-secondary-picker"),
      red: root.querySelector<HTMLInputElement>("#zc-secondary-r"),
      green: root.querySelector<HTMLInputElement>("#zc-secondary-g"),
      blue: root.querySelector<HTMLInputElement>("#zc-secondary-b"),
      swatch: root.querySelector<HTMLElement>("[data-secondary-swatch]"),
    },
  };

  let profile: ProfileDraft = emptyProfileDraft();
  let brand: BrandDraft = emptyBrandDraft();
  let logoNonce = 0;

  function sessionExpired(): void {
    window.location.assign(config.loginPath ?? "/login");
  }

  function renderPreview(): void {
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

  function renderColourWarning(): void {
    if (colourWarning === null) {
      return;
    }
    const message = brandContrastWarning(brand);
    colourWarning.textContent = message;
    colourWarning.hidden = message === "";
  }

  function setLogoStatus(message: string): void {
    if (logoStatus === null) {
      return;
    }
    logoStatus.textContent = message;
    logoStatus.hidden = message === "";
  }

  function renderLogo(): void {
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
      } else {
        logoPreview.removeAttribute("src");
        logoPreview.hidden = true;
      }
    }
    if (logoRemove !== null) {
      logoRemove.hidden = !hasLogo;
    }
  }

  function applyChannels(role: ColourRole, channels: ColourChannels): void {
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

  function storeChannels(role: ColourRole, channels: ColourChannels): void {
    if (role === "primary") {
      brand.primary = channels;
    } else {
      brand.secondary = channels;
    }
  }

  function renderProfileFields(): void {
    for (const field of PROFILE_FIELDS) {
      const input = inputByName(root, field.input);
      if (input !== null) {
        input.value = profile[field.key];
      }
    }
    renderPreview();
  }

  function readProfileForm(): ProfileDraft {
    const draft = emptyProfileDraft();
    for (const field of PROFILE_FIELDS) {
      const input = inputByName(root, field.input);
      draft[field.key] = input === null ? "" : input.value;
    }
    return draft;
  }

  function renderBrandFields(): void {
    const motto = root.querySelector<HTMLInputElement>("#zc-brand-motto");
    if (motto !== null) {
      motto.value = brand.motto;
    }
    applyChannels("primary", brand.primary);
    applyChannels("secondary", brand.secondary);
    renderPreview();
    renderColourWarning();
    renderLogo();
  }

  function renderReview(): void {
    const rows = profileReviewRows(profile);
    const targets: ReadonlyArray<[string, string]> = [
      ["[data-review-name]", rows[0]?.value ?? ""],
      ["[data-review-email]", rows[1]?.value ?? ""],
      ["[data-review-phone]", rows[2]?.value ?? ""],
      ["[data-review-website]", rows[3]?.value ?? ""],
      ["[data-review-address]", rows[4]?.value ?? ""],
    ];
    for (const [selector, value] of targets) {
      const element = root.querySelector<HTMLElement>(selector);
      if (element !== null) {
        element.textContent = value;
      }
    }
    const motto = root.querySelector<HTMLElement>("[data-review-motto]");
    if (motto !== null) {
      motto.textContent = brand.motto.trim() || "Not provided";
    }
    const logoImage = root.querySelector<HTMLImageElement>("[data-review-logo]");
    const logoText = root.querySelector<HTMLElement>("[data-review-logo-text]");
    if (logoImage !== null && logoText !== null) {
      if (brand.logoUrl !== "") {
        logoImage.src = brand.logoUrl + "?v=" + String(logoNonce);
        logoImage.hidden = false;
        logoText.textContent = "Provided";
      } else {
        logoImage.removeAttribute("src");
        logoImage.hidden = true;
        logoText.textContent = "Not provided";
      }
    }
    const primaryText = root.querySelector<HTMLElement>("[data-review-primary-text]");
    if (primaryText !== null) {
      primaryText.textContent = toCanonicalColour(brand.primary);
    }
    const secondaryText = root.querySelector<HTMLElement>("[data-review-secondary-text]");
    if (secondaryText !== null) {
      secondaryText.textContent = toCanonicalColour(brand.secondary);
    }
    const primarySwatch = root.querySelector<HTMLElement>("[data-review-primary-swatch]");
    if (primarySwatch !== null) {
      primarySwatch.style.backgroundColor = toCanonicalColour(brand.primary);
    }
    const secondarySwatch = root.querySelector<HTMLElement>("[data-review-secondary-swatch]");
    if (secondarySwatch !== null) {
      secondarySwatch.style.backgroundColor = toCanonicalColour(brand.secondary);
    }
  }

  function showStep(step: OnboardingStep, moveFocus: boolean): void {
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
      } else {
        indicator.removeAttribute("aria-current");
      }
    }
    if (loading !== null) {
      loading.hidden = true;
    }
    if (moveFocus) {
      const section = sections.get(step);
      const heading = section === undefined ? null : section.querySelector<HTMLElement>("h2");
      heading?.focus();
    }
  }

  function revealDone(): void {
    if (donePanel !== null) {
      donePanel.hidden = false;
      donePanel.focus();
    }
    if (finishButton !== null) {
      finishButton.hidden = true;
    }
  }

  async function getActivationState(): Promise<ActivationState | null> {
    const result = await apiFetch(activationUrl);
    if (!result.ok || result.data === null || typeof result.data !== "object") {
      return null;
    }
    return result.data as ActivationState;
  }

  async function load(): Promise<void> {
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

      if (
        profileResult !== null &&
        profileResult.ok &&
        profileResult.data !== null &&
        typeof profileResult.data === "object"
      ) {
        profile = profileDraftFromApi((profileResult.data as { school?: unknown }).school);
      }
      if (
        brandResult !== null &&
        brandResult.ok &&
        brandResult.data !== null &&
        typeof brandResult.data === "object"
      ) {
        brand = brandDraftFromApi((brandResult.data as { brand?: unknown }).brand);
      }
      renderProfileFields();
      renderBrandFields();

      if (!activation.ok || activation.data === null || typeof activation.data !== "object") {
        setAlert(alertBox, onboardingFailureMessage(activation.status, activation.retryAfter), "error");
        showStep("activate", false);
        return;
      }
      const state = activation.data as ActivationState;
      if (state.active === true) {
        showStep("finish", false);
        revealDone();
        return;
      }
      showStep(stepFromActivationState(state), false);
    } catch {
      setAlert(
        alertBox,
        "The server could not be reached. Check your connection and refresh the page.",
        "error",
      );
      if (loading !== null) {
        loading.hidden = true;
      }
      showStep("activate", false);
    }
  }

  // Activate --------------------------------------------------------------------------------------

  const activationForm = root.querySelector<HTMLFormElement>("[data-activation-form]");
  if (activationForm !== null) {
    const input = activationForm.querySelector<HTMLInputElement>("#zc-activation-code");
    const submit = activationForm.querySelector<HTMLButtonElement>("[data-activation-submit]");
    activationForm.addEventListener("submit", (event) => {
      event.preventDefault();
      void (async () => {
        clearAlert(alertBox);
        const parsed = readActivationCode(input === null ? "" : input.value);
        if (!parsed.valid) {
          markInvalid(input, true);
          setAlert(
            alertBox,
            "Enter the 20-character activation code from your welcome letter. It is five groups of four letters and numbers.",
            "error",
          );
          input?.focus();
          return;
        }
        setBusy(submit, true, "Activate school");
        const code = parsed.cleaned;
        try {
          const result = await apiFetch(activationUrl, { method: "POST", body: { code } });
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
            setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
            return;
          }
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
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

  const profileForm = root.querySelector<HTMLFormElement>("[data-profile-form]");
  if (profileForm !== null) {
    const submit = profileForm.querySelector<HTMLButtonElement>("[data-profile-submit]");
    profileForm.addEventListener("submit", (event) => {
      event.preventDefault();
      void (async () => {
        clearAlert(alertBox);
        const draft = readProfileForm();
        const errors: ProfileErrors = validateProfile(draft);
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
          showStep("branding", true);
          return;
        }
        setBusy(submit, true, "Save and continue");
        try {
          const result = await apiFetch(profileUrl, { method: "PATCH", body: profilePayload(draft) });
          if (result.ok) {
            if (result.data !== null && typeof result.data === "object") {
              profile = profileDraftFromApi(result.data);
            }
            showStep("branding", true);
            return;
          }
          if (result.status === 401 || result.status === 404) {
            sessionExpired();
            return;
          }
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
          setBusy(submit, false, "Save and continue");
        }
      })();
    });
  }

  // Branding --------------------------------------------------------------------------------------

  function readChannels(role: ColourRole): ColourChannels | null {
    const controls = colourControls[role];
    return channelsFromInputs(
      controls.red === null ? "" : controls.red.value,
      controls.green === null ? "" : controls.green.value,
      controls.blue === null ? "" : controls.blue.value,
    );
  }

  for (const role of ["primary", "secondary"] as const) {
    const controls = colourControls[role];
    const roleChannels = (value: string): void => {
      const channels = fromCanonicalColour(value);
      if (channels === null) {
        return;
      }
      storeChannels(role, channels);
      applyChannels(role, channels);
      renderPreview();
      renderColourWarning();
    };
    controls.picker?.addEventListener("input", () => {
      if (controls.picker !== null) {
        roleChannels(controls.picker.value);
      }
    });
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

  const mottoInput = root.querySelector<HTMLInputElement>("#zc-brand-motto");
  if (mottoInput !== null) {
    mottoInput.addEventListener("input", () => {
      brand.motto = mottoInput.value;
      renderPreview();
    });
  }

  if (logoInput !== null && typeof brandingLogoUrl === "string") {
    const logoUploadUrl: string = brandingLogoUrl;
    logoInput.addEventListener("change", () => {
      const file = logoInput.files === null ? null : (logoInput.files[0] ?? null);
      if (file === null) {
        return;
      }
      void (async () => {
        clearAlert(alertBox);
        setLogoStatus("Uploading…");
        logoInput.disabled = true;
        const form = new FormData();
        form.append("logo", file, file.name);
        try {
          const result = await apiFetch(logoUploadUrl, { method: "POST", formData: form });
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
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setLogoStatus("");
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
          logoInput.disabled = false;
          logoInput.value = "";
        }
      })();
    });
  }

  if (logoRemove !== null && typeof brandingLogoUrl === "string") {
    const logoDeleteUrl: string = brandingLogoUrl;
    logoRemove.addEventListener("click", () => {
      void (async () => {
        clearAlert(alertBox);
        setLogoStatus("Removing…");
        logoRemove.disabled = true;
        try {
          const result = await apiFetch(logoDeleteUrl, { method: "DELETE" });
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
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setLogoStatus("");
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
          logoRemove.disabled = false;
        }
      })();
    });
  }

  const brandingForm = root.querySelector<HTMLFormElement>("[data-branding-form]");
  if (brandingForm !== null) {
    const submit = brandingForm.querySelector<HTMLButtonElement>("[data-branding-submit]");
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
          showStep("review", true);
          return;
        }
        setBusy(submit, true, "Save and continue");
        try {
          const result = await apiFetch(brandingUrl, { method: "PUT", body: brandPayload(brand) });
          if (result.ok) {
            if (result.data !== null && typeof result.data === "object") {
              brand = brandDraftFromApi(result.data);
            }
            renderReview();
            showStep("review", true);
            return;
          }
          if (result.status === 401 || result.status === 404) {
            sessionExpired();
            return;
          }
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
          setBusy(submit, false, "Save and continue");
        }
      })();
    });
  }

  // Review navigation and finish ------------------------------------------------------------------

  for (const button of Array.from(root.querySelectorAll<HTMLButtonElement>("[data-goto]"))) {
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
          const result = await apiFetch(completeUrl, { method: "POST" });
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
          setAlert(alertBox, onboardingFailureMessage(result.status, result.retryAfter), "error");
        } catch {
          setAlert(
            alertBox,
            "The server could not be reached. Check your connection and try again.",
            "error",
          );
        } finally {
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
