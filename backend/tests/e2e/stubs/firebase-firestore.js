// Test stub for the Firestore SDK (e2e harness only): reads go to the harness backend.
export function getFirestore() {
  return {};
}

export function doc(_db, ...segments) {
  return { path: segments.join("/") };
}

export async function getDoc(ref) {
  const res = await fetch(`/__e2e__/doc?path=${encodeURIComponent(ref.path)}`);
  const body = await res.json();
  return { exists: () => body.exists, data: () => body.data, id: ref.path.split("/").pop() };
}
