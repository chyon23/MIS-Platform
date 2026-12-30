// Thin fetch wrapper. The token lives in sessionStorage, so it is gone when the tab closes.
const TOKEN_KEY = "mis_token";

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (t: string) => sessionStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request(path: string, opts: RequestInit = {}): Promise<Response> {
  const headers = new Headers(opts.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (opts.body && !(opts.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(`/api${path}`, { ...opts, headers });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg ?? message;
    } catch {
      /* non-JSON error body */
    }
    if (res.status === 401 && path !== "/auth/login") {
      clearToken();
      window.dispatchEvent(new Event("mis-logout"));
    }
    throw new ApiError(res.status, message);
  }
  return res;
}

export const api = async <T,>(path: string, opts?: RequestInit): Promise<T> => (await request(path, opts)).json();

export async function download(path: string, fallbackName: string) {
  const res = await request(path);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  URL.revokeObjectURL(url);
}

// The report type last chosen on any page, so every page opens on it.
const RT_KEY = "mis_report_type";
export const preferredType = (types: { code: string }[]) =>
  types.find((t) => t.code === localStorage.getItem(RT_KEY))?.code ?? types[0]?.code ?? "";
export const rememberType = (code: string) => localStorage.setItem(RT_KEY, code);

// AI availability (server switch and the company's setting), fetched once per page load.
export interface AiStatus {
  server_enabled: boolean; mode: "off" | "aggregates" | "content"; model: string;
  used_today: number; daily_limit: number; used_month: number; monthly_limit: number;
}
let aiStatus: Promise<AiStatus | null> | null = null;
export const getAiStatus = (refresh = false) => {
  if (!aiStatus || refresh) aiStatus = api<AiStatus>("/ai/status").catch(() => null);
  return aiStatus;
};

// ---- API shapes ----
export type Role = "admin" | "mis_officer" | "approver" | "submitter" | "viewer";
export interface Me { id: string; email: string; role: Role; branch_id: string | null; mfa: boolean; must_change_password: boolean }
export interface FieldSpec {
  name: string; label?: string; type: "text" | "number" | "integer" | "date"; required?: boolean;
  min?: number; max?: number; severity?: "block" | "warn"; lookup?: "sku";
}
export interface ReportType {
  code: string; name: string; cutoff: string; timezone: string; fields: FieldSpec[]; key_fields: string[];
}
export type Processing = "unprocessed" | "needs_mapping" | "accepted" | "rejected";
export interface Issue {
  code: string; severity: "block" | "warn" | "info"; row: number | null; field: string | null;
  value?: string; limit?: number; first_row?: number; master?: string; expected?: number; factors?: string;
}
export interface Branch { id: string; code: string; name: string }
export type Status = "on_time" | "late" | "rejected" | "missing" | "pending";
export interface BoardRow {
  branch_id: string; branch_code: string; branch_name: string; submission_id: string | null;
  first_at: string | null; last_at: string | null; versions: number; status: Status; processing: Processing | null;
}
export interface Board {
  report_type: string; business_date: string; cutoff: string; timezone: string;
  received: number; expected: number; summary: string; branches: BoardRow[];
}
export interface Submission {
  id: string; branch: string; original_name: string; file_kind: string; size_bytes: number;
  channel: "web" | "email"; received_at: string; processing: Processing; issues: Issue[];
}
