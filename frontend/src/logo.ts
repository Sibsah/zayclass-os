// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Bounded logo intake.
 *
 * A phone camera hands the browser a multi-megapixel photograph, but the API accepts a bounded raster
 * (``SCHOOL_LOGO_MAX_DIMENSION`` and ``SCHOOL_LOGO_MAX_BYTES``). The client scales the image down before
 * upload so a normal photo is accepted; this is convenience only. The server decodes and re-encodes
 * every upload it receives, so nothing here is a security control and the server's own bounds are what
 * hold.
 */

export const LOGO_MAX_EDGE = 1024;
export const LOGO_MAX_BYTES = 2 * 1024 * 1024;
export const LOGO_TYPES = ["image/png", "image/jpeg", "image/webp"];

export interface LogoSize {
  width: number;
  height: number;
}

/**
 * The largest size that fits inside ``maxEdge`` while preserving the aspect ratio.
 *
 * A source already within the bound is returned unchanged, so an ordinary logo is not re-encoded
 * needlessly. A non-positive dimension is treated as unusable and returned as a 1x1 target.
 */
export function scaledSize(
  width: number,
  height: number,
  maxEdge: number = LOGO_MAX_EDGE,
): LogoSize {
  const widest = Math.max(width, height);
  if (!Number.isFinite(widest) || widest <= 0) {
    return { width: 1, height: 1 };
  }
  if (widest <= maxEdge) {
    return { width: Math.round(width), height: Math.round(height) };
  }
  const ratio = maxEdge / widest;
  return {
    width: Math.max(1, Math.round(width * ratio)),
    height: Math.max(1, Math.round(height * ratio)),
  };
}

/** Whether a file already fits the intake without scaling, by type and by byte size. */
export function isUploadableAsIs(file: File): boolean {
  return LOGO_TYPES.includes(file.type) && file.size <= LOGO_MAX_BYTES;
}
