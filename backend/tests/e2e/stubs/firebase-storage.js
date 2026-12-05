// Test stub for the Cloud Storage SDK (e2e harness only): blobs live in the harness backend.
export function getStorage() {
  return {};
}

export function ref(_storage, path) {
  return { fullPath: path };
}

export async function uploadBytes(fileRef, data, metadata = {}) {
  const res = await fetch(`/__e2e__/blob?path=${encodeURIComponent(fileRef.fullPath)}`, {
    method: "PUT",
    headers: { "Content-Type": metadata.contentType || "application/octet-stream" },
    body: data,
  });
  if (!res.ok) throw new Error(`upload failed (${res.status})`);
  return { ref: fileRef, metadata };
}

export async function getDownloadURL(fileRef) {
  return `${window.location.origin}/__e2e__/blob?path=${encodeURIComponent(fileRef.fullPath)}`;
}

export async function deleteObject(fileRef) {
  await fetch(`/__e2e__/blob?path=${encodeURIComponent(fileRef.fullPath)}`, { method: "DELETE" });
}
