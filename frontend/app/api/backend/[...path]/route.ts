
import { NextRequest, NextResponse } from "next/server";

import {
  SESSION_COOKIE_NAME,
  verifySessionToken,
} from "@/lib/session";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const API_PREFIX = "/api/backend";
const MAX_REQUEST_BYTES = 64 * 1024;

type ProxyMethod = "GET" | "POST" | "DELETE";

function errorResponse(detail: string, status: number) {
  return NextResponse.json(
    { detail },
    {
      status,
      headers: { "Cache-Control": "no-store" },
    }
  );
}

/**
 * This is an explicit allowlist, not a general-purpose backend proxy.
 * Only operations required by the read-only demo and assistant are allowed.
 */
function isAllowedOperation(method: ProxyMethod, path: string): boolean {
  if (method === "GET") {
    return (
      path === "/health" ||
      path === "/inventory" ||
      /^\/inventory\/\d+\/risk$/.test(path) ||
      path === "/purchase-orders" ||
      path === "/transactions" ||
      /^\/forecasting\/\d+$/.test(path) ||
      /^\/forecasting\/\d+\/planning$/.test(path) ||
      path === "/assistant/conversations" ||
      /^\/assistant\/conversations\/\d+\/messages$/.test(path)
    );
  }

  if (method === "POST") {
    return path === "/assistant/chat";
  }

  return /^\/assistant\/conversations\/\d+$/.test(path);
}

function getBackendBaseUrl(): URL | null {
  const configuredUrl = process.env.BACKEND_API_URL?.trim();

  if (!configuredUrl) {
    return null;
  }

  try {
    const url = new URL(configuredUrl);

    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      return null;
    }

    const isLoopback = [
  "localhost",
  "127.0.0.1",
  "::1",
  "[::1]",
].includes(url.hostname.toLowerCase());

if (
  process.env.NODE_ENV === "production" &&
  url.protocol !== "https:" &&
  !isLoopback
) {
  return null;
}

    return url;
  } catch {
    return null;
  }
}

async function handleBackendRequest(
  request: NextRequest,
  method: ProxyMethod
) {
  // Verify the signed session independently of the Proxy.
  const sessionToken = request.cookies.get(SESSION_COOKIE_NAME)?.value;

  if (!verifySessionToken(sessionToken)) {
    return errorResponse("Authentication required.", 401);
  }

  const path = request.nextUrl.pathname.slice(API_PREFIX.length) || "/";

  if (!isAllowedOperation(method, path)) {
    return errorResponse("This API operation is not available in the demo.", 403);
  }

  const backendToken = process.env.DEMO_API_TOKEN?.trim();
  const backendBaseUrl = getBackendBaseUrl();

  if (!backendToken || !backendBaseUrl) {
    return errorResponse("Backend security is not configured.", 503);
  }

  let body: ArrayBuffer | undefined;

  if (method === "POST") {
    const contentType = request.headers
      .get("content-type")
      ?.split(";")[0]
      .trim()
      .toLowerCase();

    if (contentType !== "application/json") {
      return errorResponse("Expected a JSON request body.", 415);
    }

    const contentLength = Number(request.headers.get("content-length") || 0);

    if (contentLength > MAX_REQUEST_BYTES) {
      return errorResponse("Request body is too large.", 413);
    }

    try {
      body = await request.arrayBuffer();
    } catch {
      return errorResponse("Could not read request body.", 400);
    }

    if (body.byteLength > MAX_REQUEST_BYTES) {
      return errorResponse("Request body is too large.", 413);
    }

    try {
      const parsed: unknown = JSON.parse(new TextDecoder().decode(body));

      if (
        !parsed ||
        typeof parsed !== "object" ||
        Array.isArray(parsed) ||
        !("message" in parsed) ||
        typeof parsed.message !== "string" ||
        parsed.message.trim().length === 0
      ) {
        return errorResponse("A valid assistant message is required.", 400);
      }
    } catch {
      return errorResponse("Invalid JSON request body.", 400);
    }
  }

  const targetUrl = new URL(backendBaseUrl.toString());
  targetUrl.pathname =
    `${targetUrl.pathname.replace(/\/+$/, "")}${path}`;
  targetUrl.search = request.nextUrl.search;
  targetUrl.hash = "";

  try {
    const upstream = await fetch(targetUrl, {
      method,
      headers: {
        Authorization: `Bearer ${backendToken}`,
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
    });

    // Never forward an upstream redirect to the browser.
    if (upstream.status >= 300 && upstream.status < 400) {
      return errorResponse("Unexpected backend redirect.", 502);
    }

    const headers = new Headers({
      "Cache-Control": "no-store",
    });

    const responseContentType = upstream.headers.get("content-type");

    if (responseContentType) {
      headers.set("Content-Type", responseContentType);
    }

    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers,
    });
  } catch {
    return errorResponse("The backend could not be reached.", 502);
  }
}

export function GET(request: NextRequest) {
  return handleBackendRequest(request, "GET");
}

export function POST(request: NextRequest) {
  return handleBackendRequest(request, "POST");
}

export function DELETE(request: NextRequest) {
  return handleBackendRequest(request, "DELETE");
}
