import { apiFetch } from "./api.js";

export const MAX_UPLOAD_BYTES = 30 * 1024 * 1024;

async function sha256Hex(file) {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Upload a file straight to private storage through a signed URL.
 * Returns { storagePath } for a fresh upload, or { contentHash } when the
 * identical file is already stored and no bytes needed to move.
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
  if (grant.deduped) {
    return { contentHash: grant.contentHash, storagePath: null };
  }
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
