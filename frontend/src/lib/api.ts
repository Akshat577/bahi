const BASE = import.meta.env.VITE_API_URL ?? "/api";
const TOKEN_KEY = "bahi_token";
const BUSINESS_KEY = "bahi_business";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

// Fallback when the browser blocks storage (e.g. third-party iframes): the session lasts until reload.
let memoryToken: string | null = null;

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? memoryToken;
  } catch {
    return memoryToken;
  }
}

export function setToken(token: string | null) {
  memoryToken = token;
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: the session just won't survive a reload */
  }
}

/** Which of the user's businesses requests act on. Unset means their own. */
export function getBusinessId(): string | null {
  try {
    return localStorage.getItem(BUSINESS_KEY);
  } catch {
    return null;
  }
}

export function setBusinessId(id: number | null) {
  try {
    if (id) localStorage.setItem(BUSINESS_KEY, String(id));
    else localStorage.removeItem(BUSINESS_KEY);
  } catch {
    /* storage unavailable: requests use the default business */
  }
}

type Query = Record<string, string | number | null | undefined>;

/** Login and business headers every request carries. */
function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const businessId = getBusinessId();
  if (businessId) headers["X-Business-Id"] = businessId;
  return headers;
}

function buildUrl(path: string, query: Query = {}) {
  const url = new URL(BASE + path, window.location.origin);
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  return url;
}

/** Turns a failed response into an ApiError; a revoked or expired session goes back to the login page. */
async function failure(res: Response, fallback: string): Promise<never> {
  if (res.status === 401 && getToken()) {
    setToken(null);
    window.location.assign("/login");
  }
  let message = `${fallback} (${res.status})`;
  try {
    const data = await res.json();
    if (typeof data.detail === "string") message = data.detail;
    else if (Array.isArray(data.detail))
      message = data.detail
        .map((d: { loc?: unknown[]; msg: string }) => `${d.loc?.slice(1).join(".") ?? ""}: ${d.msg}`)
        .join("; ");
  } catch {
    /* non-JSON error body */
  }
  throw new ApiError(res.status, message);
}

export async function api<T>(
  path: string,
  opts: { method?: string; body?: unknown; query?: Query } = {},
): Promise<T> {
  const headers = authHeaders();
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(buildUrl(path, opts.query), {
    method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) await failure(res, "Request failed");
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Download an authenticated file (a plain link can't carry the auth header). */
export async function downloadFile(path: string, query: Query, filename: string) {
  const res = await fetch(buildUrl(path, query), { headers: authHeaders() });
  if (!res.ok) await failure(res, "Download failed");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Multipart upload with the same auth headers as api(). */
export async function uploadFile<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  form.append("file", file);
  const res = await fetch(buildUrl(path), { method: "POST", headers: authHeaders(), body: form });
  if (!res.ok) await failure(res, "Upload failed");
  return res.json() as Promise<T>;
}
