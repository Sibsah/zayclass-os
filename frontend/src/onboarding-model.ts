// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The onboarding model: which step a school is on, what the school information form accepts, and what
 * the review step is allowed to show.
 *
 * It is pure and DOM-free. The validation here mirrors the server's *rules* so an obviously invalid
 * value is caught before a request, but it is not an authority: the server validates every field again
 * and its answer is the one that counts. Nothing in this module knows a school id, a slug, a permission
 * codename or a role name, and the review rows are built from a fixed allow-list, so internal identity
 * cannot leak into the review screen by construction.
 */

import {
  contrastWarning,
  fromCanonicalColour,
  toCanonicalColour,
  type ColourChannels,
} from "./colour.js";

export type OnboardingStep =
  | "activate"
  | "identity"
  | "appearance"
  | "academics"
  | "review"
  | "finish";

export interface OnboardingStepDefinition {
  key: OnboardingStep;
  label: string;
}

/** The six steps, in order. The labels are the only onboarding vocabulary a person sees. */
export const ONBOARDING_STEPS: readonly OnboardingStepDefinition[] = [
  { key: "activate", label: "Activate" },
  { key: "identity", label: "School identity" },
  { key: "appearance", label: "Appearance" },
  { key: "academics", label: "Academics" },
  { key: "review", label: "Review" },
  { key: "finish", label: "Finish" },
];

export interface ActivationState {
  status?: string;
  onboarding?: boolean;
  active?: boolean;
  can_redeem?: boolean;
}

/**
 * Where to resume from the server's activation state.
 *
 * A school in onboarding resumes at the identity step rather than being asked for a code again,
 * which is what makes a lost redemption response recoverable: the durable read decides, never a
 * re-POST of the code. An active school is already finished.
 */
export function stepFromActivationState(state: ActivationState): OnboardingStep {
  if (state.active === true) {
    return "finish";
  }
  if (state.onboarding === true) {
    return "identity";
  }
  return "activate";
}

/**
 * The page a signed-in member lands on, decided by the server's activation state.
 *
 * A school that has not reached Active - whether it still needs a code redeemed or is part-way
 * through setup - belongs in the wizard, not the workspace. The state comes from the durable
 * ``/organization/activation`` read, so this is server-authoritative routing and not a frontend
 * guess; an unknown or unreadable state falls back to the shell, which still authorizes every call.
 */
export function landingPathForActivationState(
  state: ActivationState | null,
  paths: { shellPath?: string; onboardingPath?: string },
): string {
  const shellPath = paths.shellPath ?? "/";
  if (
    state !== null &&
    state.active !== true &&
    (state.onboarding === true || state.can_redeem === true)
  ) {
    return paths.onboardingPath ?? "/onboarding";
  }
  return shellPath;
}

export function isOnboardingStep(value: string): value is OnboardingStep {
  return ONBOARDING_STEPS.some((definition) => definition.key === value);
}

export function stepIndex(step: OnboardingStep): number {
  return ONBOARDING_STEPS.findIndex((definition) => definition.key === step);
}

export function stepAfter(step: OnboardingStep): OnboardingStep {
  const candidate = ONBOARDING_STEPS[stepIndex(step) + 1];
  return candidate === undefined ? step : candidate.key;
}

export function stepBefore(step: OnboardingStep): OnboardingStep {
  const candidate = ONBOARDING_STEPS[stepIndex(step) - 1];
  return candidate === undefined ? step : candidate.key;
}

export interface ProfileDraft {
  name: string;
  mission: string;
  officialEmail: string;
  officialPhone: string;
  officialWebsite: string;
  addressLine1: string;
  addressLine2: string;
  addressLocality: string;
  addressRegion: string;
  addressPostalCode: string;
  addressCountryCode: string;
}

export type ProfileErrors = Partial<Record<keyof ProfileDraft, string>>;

export function emptyProfileDraft(): ProfileDraft {
  return {
    name: "",
    mission: "",
    officialEmail: "",
    officialPhone: "",
    officialWebsite: "",
    addressLine1: "",
    addressLine2: "",
    addressLocality: "",
    addressRegion: "",
    addressPostalCode: "",
    addressCountryCode: "",
  };
}

function text(record: Record<string, unknown>, key: string): string {
  const candidate = record[key];
  return typeof candidate === "string" ? candidate : "";
}

/** Read the API's school object into a draft. Only these fields are read; a slug or id is ignored. */
export function profileDraftFromApi(school: unknown): ProfileDraft {
  const draft = emptyProfileDraft();
  if (school === null || typeof school !== "object") {
    return draft;
  }
  const record = school as Record<string, unknown>;
  draft.name = text(record, "name");
  draft.mission = text(record, "mission_statement");
  draft.officialEmail = text(record, "official_email");
  draft.officialPhone = text(record, "official_phone");
  draft.officialWebsite = text(record, "official_website");
  draft.addressLine1 = text(record, "address_line_1");
  draft.addressLine2 = text(record, "address_line_2");
  draft.addressLocality = text(record, "address_locality");
  draft.addressRegion = text(record, "address_region");
  draft.addressPostalCode = text(record, "address_postal_code");
  draft.addressCountryCode = text(record, "address_country_code");
  return draft;
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_CHARACTERS = new Set("0123456789+ ()-.");

/** Validate the information form. Mirrors the server's rules; the server still decides. */
export function validateProfile(draft: ProfileDraft): ProfileErrors {
  const errors: ProfileErrors = {};

  const name = draft.name.trim();
  if (name === "") {
    errors.name = "Enter the school's name.";
  } else if (name.length > 255) {
    errors.name = "The school name is too long.";
  }

  const email = draft.officialEmail.trim();
  if (email !== "" && !EMAIL.test(email)) {
    errors.officialEmail = "Enter a valid email address, or leave it blank.";
  }

  const mission = draft.mission.trim();
  if (mission.length > 2000) {
    errors.mission = "The mission statement is too long.";
  }

  const phone = draft.officialPhone.trim();
  if (phone !== "") {
    if (phone.length > 32) {
      errors.officialPhone = "The phone number is too long.";
    } else if (!/\d/.test(phone)) {
      errors.officialPhone = "The phone number must contain at least one digit.";
    } else if ([...phone].some((character) => !PHONE_CHARACTERS.has(character))) {
      errors.officialPhone = "Use only digits and the characters + ( ) - . and space.";
    }
  }

  const website = draft.officialWebsite.trim();
  if (website !== "" && !isHttpUrl(website)) {
    errors.officialWebsite = "Enter a full web address that starts with http:// or https://.";
  }

  const country = draft.addressCountryCode.trim();
  if (country !== "" && !/^[A-Za-z]{2}$/.test(country)) {
    errors.addressCountryCode = "Use the two-letter country code, for example NG.";
  }

  return errors;
}

function isHttpUrl(candidate: string): boolean {
  try {
    const url = new URL(candidate);
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname !== "";
  } catch {
    return false;
  }
}

/** The exact body ``PATCH /profile`` accepts. Never includes a slug: the server refuses to move one. */
export function profilePayload(draft: ProfileDraft): Record<string, string> {
  return {
    name: draft.name.trim(),
    mission_statement: draft.mission.trim(),
    official_email: draft.officialEmail.trim(),
    official_phone: draft.officialPhone.trim(),
    official_website: draft.officialWebsite.trim(),
    address_line_1: draft.addressLine1.trim(),
    address_line_2: draft.addressLine2.trim(),
    address_locality: draft.addressLocality.trim(),
    address_region: draft.addressRegion.trim(),
    address_postal_code: draft.addressPostalCode.trim(),
    address_country_code: draft.addressCountryCode.trim().toUpperCase(),
  };
}

export interface ReviewRow {
  label: string;
  value: string;
}

export function formatAddress(draft: ProfileDraft): string {
  const parts = [
    draft.addressLine1,
    draft.addressLine2,
    draft.addressLocality,
    draft.addressRegion,
    draft.addressPostalCode,
    draft.addressCountryCode,
  ]
    .map((part) => part.trim())
    .filter((part) => part !== "");
  return parts.length === 0 ? "Not provided" : parts.join(", ");
}

/**
 * The review rows. A fixed allow-list, so a field can only reach the review screen if it is named here.
 * School id, slug, tenant context and any permission codename are deliberately absent.
 */
export function profileReviewRows(draft: ProfileDraft): ReviewRow[] {
  return [
    { label: "School name", value: draft.name.trim() },
    { label: "Mission statement", value: draft.mission.trim() || "Not provided" },
    { label: "Official email", value: draft.officialEmail.trim() || "Not provided" },
    { label: "Official phone", value: draft.officialPhone.trim() || "Not provided" },
    { label: "Official website", value: draft.officialWebsite.trim() || "Not provided" },
    { label: "Address", value: formatAddress(draft) },
  ];
}

export interface BrandDraft {
  motto: string;
  primary: ColourChannels;
  secondary: ColourChannels;
  /**
   * The controlled same-origin path the server serves the bound school's logo from, or "" when none is
   * set. It is never a storage key: the key is server-generated and stays server-side, so the client
   * cannot name or reference another school's object.
   */
  logoUrl: string;
}

/** Neutral, non-brand starting points, used only when the API has no colour yet. */
export const DEFAULT_PRIMARY: ColourChannels = { r: 15, g: 118, b: 110 };
export const DEFAULT_SECONDARY: ColourChannels = { r: 16, g: 32, b: 31 };

export function emptyBrandDraft(): BrandDraft {
  return {
    motto: "",
    primary: { ...DEFAULT_PRIMARY },
    secondary: { ...DEFAULT_SECONDARY },
    logoUrl: "",
  };
}

/** Read the API's brand object. A colour the API returns is kept exactly; it is never re-derived. */
export function brandDraftFromApi(brand: unknown): BrandDraft {
  const draft = emptyBrandDraft();
  if (brand === null || typeof brand !== "object") {
    return draft;
  }
  const record = brand as Record<string, unknown>;
  if (typeof record.motto === "string") {
    draft.motto = record.motto;
  }
  if (typeof record.logo_url === "string") {
    draft.logoUrl = record.logo_url;
  }
  const primary =
    typeof record.primary_colour === "string" ? fromCanonicalColour(record.primary_colour) : null;
  if (primary !== null) {
    draft.primary = primary;
  }
  const secondary =
    typeof record.secondary_colour === "string" ? fromCanonicalColour(record.secondary_colour) : null;
  if (secondary !== null) {
    draft.secondary = secondary;
  }
  return draft;
}

/**
 * The exact body ``PUT /branding`` accepts. The logo is deliberately absent: bytes travel only through
 * the server-validated multipart upload (``POST /branding/logo``), so this JSON body can never set a
 * storage key or smuggle an unvalidated file past the decoder. The two colours are sent independently
 * and always in canonical form.
 */
export function brandPayload(draft: BrandDraft): Record<string, string> {
  return {
    motto: draft.motto.trim(),
    primary_colour: toCanonicalColour(draft.primary),
    secondary_colour: toCanonicalColour(draft.secondary),
  };
}

/** The contrast warning for the two chosen colours, or "" when they are easy to tell apart. */
export function brandContrastWarning(draft: BrandDraft): string {
  return contrastWarning(draft.primary, draft.secondary);
}
