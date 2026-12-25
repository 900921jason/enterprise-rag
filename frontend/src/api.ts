// Bearer token kept in sessionStorage (cleared when the tab closes).
export type Department = "engineering" | "hr" | "finance" | "public";
export const DEPARTMENTS: Department[] = ["engineering", "hr", "finance", "public"];

export interface Principal { user: string; department: Department; can_upload: boolean }
export interface Source {
  n: number; chunk_id: string; document_id: string; title: string; page: number | null;
  department: Department; snippet: string; score: number;
}
export interface Done { ttft_ms: number | null; total_latency_ms: number; cache_hit: boolean; guardrail: string | null }
export interface Doc {
  id: string; title: string; department: Department; status: "PENDING" | "PROCESSING" | "READY" | "FAILED";
  error_message: string | null; uploaded_by: string; created_at: string; chunks: number;
}

const KEY = "rag.token";
export const getToken = () => sessionStorage.getItem(KEY);
export const setToken = (t: string | null) => (t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY));

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

let onExpired = () => {};
/** Called when the server no longer accepts the token, so that the app can show the login form. */
export const setExpiredHandler = (f: () => void) => { onExpired = f; };

async function failure(r: Response): Promise<ApiError> {
  const body = await r.json().catch(() => ({}));
  if (r.status === 401) { setToken(null); onExpired(); }
  return new ApiError(r.status, body?.error?.code ?? String(r.status), body?.error?.message ?? r.statusText);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const r = await fetch(`/api/v1${path}`, { ...init, headers });
  if (!r.ok) throw await failure(r);
  return r.json() as Promise<T>;
}

export interface StreamHandlers {
  onSources(s: Source[]): void;
  onToken(t: string): void;
  onCitations(answer: string, cited: number[]): void;
  onDone(d: Done): void;
  onError(code: string, message: string): void;
}

/** POST + Server-Sent Events. EventSource only supports GET, so the stream is parsed by hand. */
export async function streamChat(query: string, h: StreamHandlers, signal?: AbortSignal): Promise<void> {
  const r = await fetch("/api/v1/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken() ?? ""}` },
    body: JSON.stringify({ query }),
    signal,
  });
  if (!r.ok || !r.body) {
    const e = await failure(r);
    h.onError(e.code, e.message);
    return;
  }
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (!data) continue;
      const payload = JSON.parse(data);
      if (event === "sources") h.onSources(payload.sources);
      else if (event === "token") h.onToken(payload.text);
      else if (event === "citations") h.onCitations(payload.answer, payload.cited);
      else if (event === "done") h.onDone(payload);
      else if (event === "error") h.onError(payload.code, payload.message);
    }
  }
}
