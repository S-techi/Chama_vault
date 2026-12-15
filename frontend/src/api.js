// Thin fetch wrapper. Tokens live in localStorage for simplicity; see README "production hardening"
// for the httpOnly-cookie alternative.
const BASE = import.meta.env.VITE_API_BASE || "";
const KEY = "chama_tokens";

export const tokens = {
  get: () => JSON.parse(localStorage.getItem(KEY) || "null"),
  set: (t) => localStorage.setItem(KEY, JSON.stringify(t)),
  clear: () => localStorage.removeItem(KEY),
};

async function refresh() {
  const t = tokens.get();
  if (!t?.refresh) return false;
  const r = await fetch(`${BASE}/api/auth/refresh/`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: t.refresh }),
  });
  if (!r.ok) return false;
  tokens.set({ ...t, ...(await r.json()) });
  return true;
}

export class ApiError extends Error {
  constructor(message, data, status) { super(message); this.data = data; this.status = status; }
}

function messageFrom(data, status) {
  if (!data) return `Request failed (${status})`;
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  const first = Object.entries(data)[0];
  if (!first) return `Request failed (${status})`;
  const [k, v] = first;
  const text = Array.isArray(v) ? v[0] : typeof v === "object" ? JSON.stringify(v) : v;
  return k === "non_field_errors" ? text : `${k.replace(/_/g, " ")}: ${text}`;
}

export async function api(path, { method = "GET", body, auth = true, raw = false } = {}, retry = true) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const t = tokens.get();
  // public endpoints must not carry a possibly-expired token (DRF would 401 them)
  if (auth && !path.startsWith("/setup/status") && t?.access) headers.Authorization = `Bearer ${t.access}`;
  const r = await fetch(`${BASE}/api${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (r.status === 401 && auth && retry && (await refresh())) return api(path, { method, body, auth, raw }, false);
  if (raw) {
    if (!r.ok) throw new ApiError("Download failed", null, r.status);
    return r.blob();
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(messageFrom(data, r.status), data, r.status);
  return data;
}

export async function download(path, filename) {
  const blob = await api(path, { raw: true });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}
