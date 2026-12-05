import "server-only";

import { cookies } from "next/headers";

import {
  SESSION_COOKIE_NAME,
  verifySessionToken,
} from "@/lib/session";

export {
  createSessionToken,
  isValidLoginEmail,
  isValidLoginPassword,
  SESSION_COOKIE_NAME,
  SESSION_MAX_AGE_SECONDS,
  verifySessionToken,
} from "@/lib/session";

/**
 * Validate the current request's session cookie.
 * Use only in server-side code.
 */
export async function hasValidSession(): Promise<boolean> {
  const cookieStore = await cookies();

  return verifySessionToken(
    cookieStore.get(SESSION_COOKIE_NAME)?.value
  );
}