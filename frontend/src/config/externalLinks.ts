// Frontend-only config for external service URLs.
// Links to SearchForAlpha and Congress Trading: src/config/siblingApps.ts.
const KOFI_BASE_URL = "https://ko-fi.com";
const KOFI_USERNAME_FALLBACK = "noeinkan";

export const KOFI_URL: string =
  (import.meta.env.VITE_KOFI_URL as string | undefined)?.replace(/\/+$/, "") ||
  `${KOFI_BASE_URL}/${KOFI_USERNAME_FALLBACK}`;
