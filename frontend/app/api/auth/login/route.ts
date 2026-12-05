import { NextRequest, NextResponse } from "next/server";

import {
  createSessionToken,
  isValidLoginEmail,
  isValidLoginPassword,
  SESSION_COOKIE_NAME,
  SESSION_MAX_AGE_SECONDS,
} from "@/lib/auth";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function isSameOriginRequest(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  const forwardedProto = request.headers
    .get("x-forwarded-proto")
    ?.split(",")[0]
    .trim();

  if (!origin || !host) {
    return false;
  }

  try {
    const originUrl = new URL(origin);
    const expectedProtocol =
      forwardedProto
        ? `${forwardedProto}:`
        : new URL(request.url).protocol;

    return (
      originUrl.host.toLowerCase() === host.toLowerCase() &&
      originUrl.protocol === expectedProtocol
    );
  } catch {
    return false;
  }
}

export async function POST(request: NextRequest) {
  if (!isSameOriginRequest(request)) {
    return NextResponse.json(
      { detail: "Invalid request origin." },
      { status: 403 }
    );
  }

  if (
  !process.env.DEMO_LOGIN_EMAIL ||
  !process.env.DEMO_LOGIN_PASSWORD
) {
    return NextResponse.json(
      { detail: "Login is not configured." },
      { status: 503 }
    );
  }

  let body: unknown;

  try {
    body = await request.json();
  } catch {
    return NextResponse.json(
      { detail: "Invalid request body." },
      { status: 400 }
    );
  }

  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return NextResponse.json(
      { detail: "Invalid request body." },
      { status: 400 }
    );
  }

  const email = (body as Record<string, unknown>).email;
const password = (body as Record<string, unknown>).password;

if (
  typeof email !== "string" ||
  email.length > 254 ||
  typeof password !== "string" ||
  password.length === 0 ||
  password.length > 1024 ||
  !isValidLoginEmail(email) ||
  !isValidLoginPassword(password)
) {
  return NextResponse.json(
    { detail: "Invalid email or password." },
    { status: 401 }
  );
}

let token: string;

try {
  token = createSessionToken();
} catch {
  return NextResponse.json(
    { detail: "Login security is not configured." },
    { status: 503 }
  );
}

  const response = NextResponse.json({ authenticated: true });

  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: token,
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_MAX_AGE_SECONDS,
    priority: "high",
  });

  response.headers.set("Cache-Control", "no-store");

  return response;
}
