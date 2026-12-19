import { API_BASE_URL, clearSession, getToken } from "./session.js?v=20261220-1";

/**
 * Rebuild a request URL from an allowlisted same-origin API path.
 *
 * Only paths under /api/ on the configured API base are accepted. Absolute
 * URLs, protocol-relative URLs, backslashes, fragments, dot segments, and
 * empty segments are rejected, so a caller-supplied value can never steer
 * the request (which carries the student's ID token) to another origin or
 * outside the API namespace. Each path segment and query pair is decoded
 * and re-encoded, so the URL sent is constructed here, not passed through.
 */
function validatedApiUrl(path) {
  if (typeof path !== "string" || !path.startsWith("/api/")) {
    throw new Error("API path must start with /api/");
  }
  if (/[\u0000-\u0020\\#]/.test(path)) {
    throw new Error("API path contains forbidden characters");
  }
  const queryStart = path.indexOf("?");
  const rawPath = queryStart === -1 ? path : path.slice(0, queryStart);
  const rawQuery = queryStart === -1 ? "" : path.slice(queryStart + 1);
  const segments = rawPath.slice(1).split("/");
  if (segments.length < 2 || segments[0] !== "api") {
    throw new Error("API path must start with /api/");
  }
  const encodedSegments = segments.map((segment) => {
    let decoded;
    try {
      decoded = decodeURIComponent(segment);
    } catch {
      throw new Error("API path contains invalid encoding");
    }
    if (!decoded || decoded === "." || decoded === "..") {
      throw new Error("API path contains an invalid segment");
    }
    return encodeURIComponent(decoded);
  });
  // Build the request URL on a fixed base only: the configured API origin,
  // or this page's own origin when the API is same-origin. Any path, query,
  // fragment, or credentials on the configured base are discarded, and the
  // validated segments are assigned as the pathname, so the caller value
  // can never change the scheme, host, or port of the request.
  const configuredBase = API_BASE_URL ? new URL(API_BASE_URL) : new URL(window.location.origin);
  if (
    (configuredBase.protocol !== "http:" && configuredBase.protocol !== "https:") ||
    configuredBase.username ||
    configuredBase.password
  ) {
    throw new Error("API base URL is not a trusted origin");
  }
  const url = new URL(configuredBase.origin);
  url.pathname = `/${encodedSegments.join("/")}`;
  if (rawQuery) {
    for (const [key, value] of new URLSearchParams(rawQuery).entries()) {
      url.searchParams.append(key, value);
    }
  }
  if (url.origin !== configuredBase.origin || !url.pathname.startsWith("/api/")) {
    throw new Error("API path must start with /api/");
  }
  return url.href;
}

/**
 * Send an authenticated request to the lockedin FastAPI backend.
 * @param {string} path - API path starting with /api/...
 * @param {RequestInit & { auth?: boolean }} [options]
 */
export async function apiFetch(path, options = {}) {
  const url = validatedApiUrl(path);
  const { auth: requireAuth = true, headers = {}, timeoutMs = 30000, ...rest } = options;
  const finalHeaders = new Headers(headers);

  if (!finalHeaders.has("Content-Type") && !(rest.body instanceof FormData)) {
    finalHeaders.set("Content-Type", "application/json");
  }

  if (requireAuth) {
    const token = getToken();
    if (!token) {
      throw new Error("Not signed in");
    }
    finalHeaders.set("Authorization", `Bearer ${token}`);
  }

  let response;
  try {
    response = await fetch(url, {
      ...rest,
      headers: finalHeaders,
      signal: rest.signal || AbortSignal.timeout(timeoutMs),
    });
  } catch (err) {
    if (err?.name === "TimeoutError" || err?.name === "AbortError") {
      const timeoutError = new Error("The request took too long. Check your connection and try again.");
      timeoutError.isTimeout = true;
      throw timeoutError;
    }
    throw err;
  }

  if (!response.ok) {
    const text = await response.text();
    const retryAfter = Number(response.headers.get("Retry-After")) || null;
    let message = errorMessage(text, response.status);
    if (response.status === 429 && retryAfter && !message.includes("seconds")) {
      message += ` Try again in about ${retryAfter} seconds.`;
    }
    if (response.status === 401 && requireAuth) clearSession();
    const error = new ApiError(message, response.status, text);
    error.retryAfter = retryAfter;
    throw error;
  }

  if (response.status === 204) {
    return null;
  }
  return response.json();
}

/** Error thrown for non-2xx API responses; `message` is the readable detail. */
export class ApiError extends Error {
  constructor(message, status, body) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

function errorMessage(text, status) {
  try {
    const parsed = JSON.parse(text);
    if (typeof parsed.detail === "string") return parsed.detail;
    if (parsed.detail && typeof parsed.detail.message === "string") return parsed.detail.message;
    if (Array.isArray(parsed.detail) && parsed.detail[0]?.msg) {
      return parsed.detail.map((d) => d.msg).join("; ");
    }
  } catch {
    // Not JSON: fall through.
  }
  return text || `Request failed (HTTP ${status})`;
}

/**
 * GET with a short sessionStorage cache for slow-changing reference data
 * (university catalog). Never use for personal or mutable data.
 */
export async function cachedApiFetch(path, ttlMs = 10 * 60 * 1000, options = {}) {
  const key = `lockedin_cache:${path}`;
  try {
    const raw = window.sessionStorage.getItem(key);
    if (raw) {
      const { at, data } = JSON.parse(raw);
      if (Date.now() - at < ttlMs) return data;
    }
  } catch { /* storage unavailable: fall through to network */ }
  const data = await apiFetch(path, options);
  try {
    window.sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), data }));
  } catch { /* quota: caching is best-effort */ }
  return data;
}
