
import "server-only";

import { createHash, createHmac, timingSafeEqual } from "node:crypto";

export const SESSION_COOKIE_NAME = "inventra_session";
export const SESSION_MAX_AGE_SECONDS = 12 * 60 * 60;

const SESSION_VERSION = 1;

interface SessionPayload {
  v: number;
  exp: number;
}

function getSessionSecret(): string | null {
  const secret = process.env.SESSION_SECRET;

  if (!secret || Buffer.byteLength(secret, "utf8") < 32) {
    return null;
  }

  return secret;
}

export function isValidLoginPassword(password: string): boolean {
  const expected = process.env.DEMO_LOGIN_PASSWORD;

  if (!expected || !password) {
    return false;
  }

  const expectedHash = createHash("sha256").update(expected).digest();
  const suppliedHash = createHash("sha256").update(password).digest();

  return timingSafeEqual(expectedHash, suppliedHash);
}

export function createSessionToken(): string {
  const secret = getSessionSecret();

  if (!secret) {
    throw new Error("Session security is not configured.");
  }

  const payload: SessionPayload = {
    v: SESSION_VERSION,
    exp: Math.floor(Date.now() / 1000) + SESSION_MAX_AGE_SECONDS,
  };

  const encodedPayload = Buffer.from(JSON.stringify(payload)).toString(
    "base64url"
  );

  const signature = createHmac("sha256", secret)
    .update(encodedPayload)
    .digest("base64url");

  return `${encodedPayload}.${signature}`;
}

export function verifySessionToken(
  token: string | undefined | null
): boolean {
  if (!token) return false;

  const secret = getSessionSecret();
  if (!secret) return false;

  const parts = token.split(".");
  if (parts.length !== 2 || !parts[0] || !parts[1]) return false;

  const [encodedPayload, suppliedSignature] = parts;

  if (
    !/^[A-Za-z0-9_-]+$/.test(encodedPayload) ||
    !/^[A-Za-z0-9_-]+$/.test(suppliedSignature)
  ) {
    return false;
  }

  const expectedSignature = createHmac("sha256", secret)
    .update(encodedPayload)
    .digest("base64url");

  const expectedBuffer = Buffer.from(expectedSignature, "utf8");
  const suppliedBuffer = Buffer.from(suppliedSignature, "utf8");

  if (
    expectedBuffer.length !== suppliedBuffer.length ||
    !timingSafeEqual(expectedBuffer, suppliedBuffer)
  ) {
    return false;
  }

  let payload: unknown;

  try {
    payload = JSON.parse(
      Buffer.from(encodedPayload, "base64url").toString("utf8")
    );
  } catch {
    return false;
  }

  if (!payload || typeof payload !== "object") return false;

  const session = payload as Partial<SessionPayload>;

  return (
    session.v === SESSION_VERSION &&
    typeof session.exp === "number" &&
    Number.isSafeInteger(session.exp) &&
    session.exp > Math.floor(Date.now() / 1000)
  );
}

export function isValidLoginEmail(email: string): boolean {
  const expected = process.env.DEMO_LOGIN_EMAIL;

  if (!expected || !email) {
    return false;
  }

  const expectedHash = createHash("sha256")
    .update(expected.trim().toLowerCase())
    .digest();

  const suppliedHash = createHash("sha256")
    .update(email.trim().toLowerCase())
    .digest();

  return timingSafeEqual(expectedHash, suppliedHash);
}