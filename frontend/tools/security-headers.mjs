// The browser security headers of the staff app and the client portal (ST-WEB-01, ST-WEB-03; SECURITY_ARCHITECTURE
// §7). One policy, in force in two places: at the edge in cells (infra/tofu/modules/cell, checked by
// tools/check-csp.mjs) and in `vite preview`, which the browser tests run against, so every journey runs under it.
//
// Scripts, styles and fonts come only from the app itself, never inline. Trusted Types are required: nothing may
// write HTML into the page from a string. Uploads go straight to storage, and the portal's logo and approval images
// are redirects to it, so its origin is allowed for connections and images.

/** @param {string} storage the file storage's origin (S3 in cells, SeaweedFS locally) */
export function contentSecurityPolicy(storage) {
  return [
    "default-src 'self'",
    `img-src 'self' data: blob: ${storage}`,
    "style-src 'self'",
    "font-src 'self'",
    `connect-src 'self' ${storage}`,
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
    "require-trusted-types-for 'script'",
    "trusted-types 'none'",
  ].join('; ');
}

/**
 * Sent with the policy everywhere it is (ZAP baseline, `make dast`): no camera, microphone, location, payment or USB
 * (passkeys stay allowed), and no window from another origin keeps a handle on the app's.
 */
export const HARDENING = {
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
  'Cross-Origin-Opener-Policy': 'same-origin',
};

export const CELL_STORAGE = 'https://*.amazonaws.com';
export const LOCAL_STORAGE = 'http://127.0.0.1:8333';
export const REPORTS = '/__csp-report'; // locally only: the browser tests' violation reports

/** The headers `vite preview` sends; with a report address, every violation is collected for the browser tests. */
export function previewHeaders(storage = LOCAL_STORAGE) {
  return {
    'Content-Security-Policy': `${contentSecurityPolicy(storage)}; report-uri ${REPORTS}`,
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'same-origin',
    ...HARDENING,
  };
}
