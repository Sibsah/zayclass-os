// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The bootstrap payload the server embeds in the page, and the shapes the API returns. The payload
 * names endpoints and branding only; it never carries a credential or an authorization decision.
 * Nothing here is persisted: the CSRF proof lives in memory for the page's lifetime (http.ts), and
 * the session token stays in its HttpOnly cookie.
 */

export interface SchoolSummary {
  id: string;
  name: string;
  slug: string;
  motto?: string;
  primaryColour?: string;
  secondaryColour?: string;
  logoUrl?: string;
}

export interface BrandSummary {
  productName?: string;
  shortName?: string;
  tagline?: string;
  supportEmail?: string;
  themeColour?: string;
  privacyPolicyUrl?: string;
  termsUrl?: string;
}

export interface BootstrapConfig {
  page?: string;
  plane?: string;
  brand?: BrandSummary;
  school?: SchoolSummary | null;
  staticUrl?: string;
  csrfToken?: string;
  meUrl?: string;
  loginUrl?: string;
  logoutUrl?: string;
  sessionsUrl?: string;
  activationUrl?: string;
  profileUrl?: string;
  brandingUrl?: string;
  brandingLogoUrl?: string;
  onboardingCompleteUrl?: string;
  dashboardUrl?: string;
  studentIdentityUrl?: string;
  studentCardPath?: string;
  attendanceUrl?: string;
  academicsOverviewUrl?: string;
  academicsSessionsUrl?: string;
  academicsTermsUrl?: string;
  academicsClassesUrl?: string;
  academicsSubjectsUrl?: string;
  claimStatusUrl?: string;
  claimOpenUrl?: string;
  claimEmailChallengeUrl?: string;
  claimAccountUrl?: string;
  claimAccountMfaUrl?: string;
  claimAuthenticateUrl?: string;
  claimMfaUrl?: string;
  claimAcceptUrl?: string;
  stepUpUrl?: string;
  mfaEnrollUrl?: string;
  mfaVerifyUrl?: string;
  mfaRecoveryUrl?: string;
  mfaDisableUrl?: string;
  passwordChangeUrl?: string;
  loginPath?: string;
  shellPath?: string;
  onboardingPath?: string;
}

export interface PrincipalSummary {
  email?: string;
}

export interface SessionSummary {
  expires_at?: string;
  mfa_satisfied?: boolean;
}

export interface MeContext {
  principal?: PrincipalSummary;
  school?: SchoolSummary | null;
  permissions?: string[];
  session?: SessionSummary | null;
}

const BOOTSTRAP_ID = "zc-bootstrap";

/** Read the JSON the server embedded. Never throws into the page. */
export function readBootstrap(): BootstrapConfig {
  const element = document.getElementById(BOOTSTRAP_ID);
  if (element === null) {
    return {};
  }
  try {
    const parsed: unknown = JSON.parse(element.textContent || "{}");
    if (parsed !== null && typeof parsed === "object") {
      return parsed as BootstrapConfig;
    }
    return {};
  } catch {
    return {};
  }
}
