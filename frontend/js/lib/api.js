import { API_BASE_URL, auth } from "./firebase.js";

/**
 * Send an authenticated request to the lockedin FastAPI backend.
 * @param {string} path - API path starting with /api/...
 * @param {RequestInit & { auth?: boolean }} [options]
 */
export async function apiFetch(path, options = {}) {
  const { auth: requireAuth = true, headers = {}, ...rest } = options;
  const finalHeaders = new Headers(headers);

  if (!finalHeaders.has("Content-Type") && !(rest.body instanceof FormData)) {
    finalHeaders.set("Content-Type", "application/json");
  }

  if (requireAuth) {
    const user = auth.currentUser;
    if (!user) {
      throw new Error("Not signed in");
    }
    const token = await user.getIdToken();
    finalHeaders.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    headers: finalHeaders,
  });

  if (!response.ok) {
    const text = await response.text();
    const retryAfter = Number(response.headers.get("Retry-After")) || null;
    let message = errorMessage(text, response.status);
    if (response.status === 429 && retryAfter && !message.includes("seconds")) {
      message += ` Try again in about ${retryAfter} seconds.`;
    }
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
