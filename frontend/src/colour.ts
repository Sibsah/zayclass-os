// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Colour arithmetic for the branding step.
 *
 * A school chooses exactly two colours, each as three integer channels. Every value that leaves this
 * module is a lowercase ``#rrggbb`` string, which is the only form the API accepts, and every value
 * that enters is converted without loss. Nothing here derives one colour from the other and nothing
 * rewrites a chosen colour to improve its contrast: a poor combination is reported and the choice is
 * left as the person made it. Pure and DOM-free so it can be unit tested without a browser.
 */

export interface ColourChannels {
  r: number;
  g: number;
  b: number;
}

const CANONICAL = /^#[0-9a-f]{6}$/;
const CHANNEL_INPUT = /^\d{1,3}$/;

/** Clamp a channel into the 0-255 range an eight-bit colour uses. */
export function clampChannel(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.min(255, Math.max(0, Math.trunc(value)));
}

/**
 * Read one channel from a form field, or null when it is not a whole number in range.
 *
 * An empty value, a negative value, one above 255, a fraction and any non-numeric text are all
 * refused, so the caller can tell an incomplete entry from a valid zero.
 */
export function parseChannel(raw: string): number | null {
  const trimmed = raw.trim();
  if (!CHANNEL_INPUT.test(trimmed)) {
    return null;
  }
  const value = Number(trimmed);
  if (value < 0 || value > 255) {
    return null;
  }
  return value;
}

/** Three channel fields into channels, or null when any one is not a complete valid value. */
export function channelsFromInputs(red: string, green: string, blue: string): ColourChannels | null {
  const r = parseChannel(red);
  const g = parseChannel(green);
  const b = parseChannel(blue);
  if (r === null || g === null || b === null) {
    return null;
  }
  return { r, g, b };
}

function hexPair(value: number): string {
  return clampChannel(value).toString(16).padStart(2, "0");
}

/** Channels to the lowercase canonical form the API stores. */
export function toCanonicalColour(colour: ColourChannels): string {
  return "#" + hexPair(colour.r) + hexPair(colour.g) + hexPair(colour.b);
}

/** A #rrggbb value to channels, case-insensitively, or null when it is not a six-digit hex colour. */
export function fromCanonicalColour(value: string): ColourChannels | null {
  const candidate = value.trim().toLowerCase();
  if (!CANONICAL.test(candidate)) {
    return null;
  }
  return {
    r: parseInt(candidate.slice(1, 3), 16),
    g: parseInt(candidate.slice(3, 5), 16),
    b: parseInt(candidate.slice(5, 7), 16),
  };
}

function linearise(component: number): number {
  const value = clampChannel(component) / 255;
  return value <= 0.03928 ? value / 12.92 : Math.pow((value + 0.055) / 1.055, 2.4);
}

/** WCAG relative luminance of a colour. */
export function relativeLuminance(colour: ColourChannels): number {
  return 0.2126 * linearise(colour.r) + 0.7152 * linearise(colour.g) + 0.0722 * linearise(colour.b);
}

/** The WCAG contrast ratio between two colours, always at least 1. */
export function contrastRatio(a: ColourChannels, b: ColourChannels): number {
  const first = relativeLuminance(a);
  const second = relativeLuminance(b);
  const lighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (lighter + 0.05) / (darker + 0.05);
}

/**
 * WCAG 1.4.11 asks a non-text graphic to reach 3:1 against what it sits beside. The two brand colours
 * are shown together, so below that ratio they are reported as hard to tell apart. The colours are never
 * changed: the warning is copy, and the person decides.
 */
export const MIN_DISTINGUISHABLE_CONTRAST = 3;

export function contrastWarning(primary: ColourChannels, secondary: ColourChannels): string {
  if (contrastRatio(primary, secondary) >= MIN_DISTINGUISHABLE_CONTRAST) {
    return "";
  }
  return (
    "These two colours are very close to each other. Choose colours with more contrast so they stay " +
    "easy to tell apart. Your current choice is kept."
  );
}
