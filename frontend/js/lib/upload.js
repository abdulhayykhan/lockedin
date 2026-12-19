import { apiFetch } from "./api.js?v=20261219-12";

export const MAX_UPLOAD_BYTES = 30 * 1024 * 1024;

async function sha256Hex(file) {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Upload a file straight to private storage through a signed URL.
 * Returns { storagePath, contentHash }. There is no dedupe shortcut:
 * the server never confirms whether a hash already exists, so the bytes
 * always move and identical content is stored once at ingest.
 */
export async function uploadStudyFile(file, mimeType) {
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error(`${file.name} is larger than 30 MB.`);
  }
  const contentHash = await sha256Hex(file);
  const grant = await apiFetch("/api/vault/upload-url", {
    method: "POST",
    body: JSON.stringify({
      fileName: file.name,
      mimeType,
      sizeBytes: file.size,
      contentHash,
    }),
  });
  const response = await fetch(grant.uploadUrl, {
    method: "PUT",
    headers: { "Content-Type": mimeType, "x-upsert": "false" },
    body: file,
  });
  if (!response.ok) {
    throw new Error(`${file.name}: upload failed (${response.status}). Try again.`);
  }
  return { storagePath: grant.storagePath, contentHash };
}
