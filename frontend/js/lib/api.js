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
    throw new Error(text || `HTTP ${response.status}`);
  }

  return response.json();
}
