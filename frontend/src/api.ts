export type User = { id: number; username: string; name: string; role: string; role_label: string; office: { id: number; name: string } | null };
export type Doc = {
  id: string; tracking_number: string | null; title: string; category: string; confidentiality: string;
  status: string; status_label: string; channel: string; submitter_name: string; current_office_name: string | null;
  due_date: string | null; is_overdue: boolean; created_at: string; updated_at: string;
  description?: string; submitter_email?: string; physical_location?: string; pending_office?: string | null;
  attachments?: { id: number; original_name: string; size: number; version: number; sha256: string }[];
  routings?: { id: number; from_office: string | null; to_office: string; status: string; note: string; sent_at: string; received_at: string | null }[];
  history?: { id: number; action: string; actor: string; to_status: string; detail: { note?: string }; created_at: string }[];
  actions?: string[];
};
export type Office = { id: number; name: string };

function cookie(name: string) {
  return document.cookie.split("; ").find((c) => c.startsWith(name + "="))?.split("=")[1] ?? "";
}

export class ApiError extends Error {}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const method = opts.method ?? (opts.body || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRFToken"] = decodeURIComponent(cookie("csrftoken"));
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }
  const res = await fetch("/api" + path, { method, headers, body, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.detail ?? Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(" ") : v}`).join("; ");
    throw new ApiError(msg || `Request failed (${res.status})`);
  }
  return data as T;
}

export const ensureCsrf = () => api("/auth/csrf/");
export const STATUS_TONE: Record<string, string> = {
  submitted: "muted", verified: "muted", registered: "info", routed: "warn", received: "info", processing: "info",
  under_review: "warn", revision_requested: "warn", approved: "ok", rejected: "bad", completed: "ok", archived: "muted",
};
