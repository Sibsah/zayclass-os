// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The School Activation Code, as the client may handle it.
 *
 * The canonical form is five groups of four drawn from a 32-character alphabet that omits the
 * easily-confused I, O, 0 and 1 (the server's ``control_plane/subscriptions/codes.py`` uses the same
 * alphabet). This module is pure and stores nothing: a caller cleans the typed value, sends the twenty
 * significant characters once, and drops them. The code is never placed in a URL, a log, a cache, an
 * analytics payload or any browser storage, and only the server decides whether it is valid. The client
 * check exists so an obvious typo is caught before a request, not as an authority.
 */

export const ACTIVATION_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
export const ACTIVATION_CODE_GROUP_LENGTH = 4;
export const ACTIVATION_CODE_GROUPS = 5;
export const ACTIVATION_CODE_LENGTH = ACTIVATION_CODE_GROUP_LENGTH * ACTIVATION_CODE_GROUPS;

export interface ActivationCodeInput {
  /** The significant characters only, upper-cased, with separators removed. */
  cleaned: string;
  /** The grouped display form, or "" when the cleaned value is not yet a complete valid code. */
  canonical: string;
  valid: boolean;
}

/**
 * Remove the separators a person or a paste may include, then upper-case.
 *
 * Only whitespace and hyphens are removed, and nothing is reordered or invented, so the significant
 * characters are exactly what was typed. A character outside the alphabet is preserved and fails
 * validation rather than being silently dropped.
 */
export function cleanActivationCode(raw: string): string {
  return raw.replace(/[\s-]+/g, "").toUpperCase();
}

export function isActivationCodeValid(cleaned: string): boolean {
  if (cleaned.length !== ACTIVATION_CODE_LENGTH) {
    return false;
  }
  for (const character of cleaned) {
    if (!ACTIVATION_CODE_ALPHABET.includes(character)) {
      return false;
    }
  }
  return true;
}

/** The grouped display form, or "" when the cleaned value is not yet a full valid code. */
export function formatActivationCode(cleaned: string): string {
  if (!isActivationCodeValid(cleaned)) {
    return "";
  }
  const groups: string[] = [];
  for (let index = 0; index < cleaned.length; index += ACTIVATION_CODE_GROUP_LENGTH) {
    groups.push(cleaned.slice(index, index + ACTIVATION_CODE_GROUP_LENGTH));
  }
  return groups.join("-");
}

/** Parse a raw typed or pasted value into its significant, canonical and validity forms. */
export function readActivationCode(raw: string): ActivationCodeInput {
  const cleaned = cleanActivationCode(raw);
  const valid = isActivationCodeValid(cleaned);
  return { cleaned, canonical: valid ? formatActivationCode(cleaned) : "", valid };
}
