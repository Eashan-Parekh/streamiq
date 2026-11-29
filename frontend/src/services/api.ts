import type { Analysis, Candidate, Clip, DetectionSettings, ImportResponse, Job, MonitorConfig, MonitorStatus, Session, TwitchStatus } from "../types";

function errorText(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.slice(1).join(".") ?? ""} ${d.msg}`.trim()).join("; ");
  }
  return status >= 500 ? "The StreamIQ backend hit an error or is not running." : `Request failed (HTTP ${status}).`;
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Cannot reach the StreamIQ backend. Is it running?");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorText(data, response.status));
  return data as T;
}

export const api = {
  twitch: () => request<{ twitch: TwitchStatus }>("/status").then((r) => r.twitch),
  deviceStart: () => request("/twitch/device/start", "POST"),
  forgetToken: () => request("/twitch/token", "DELETE"),
  capture: (action: "connect" | "start" | "stop" | "disconnect", channel?: string) =>
    request(`/capture/${action}`, "POST", action === "connect" || action === "start" ? { channel } : undefined),
  files: () => request<{ directory: string; files: { name: string; size: number; modified: number }[] }>("/files"),
  importFile: (name: string) => request<ImportResponse>("/files/import", "POST", { name }),
  sessions: () => request<{ sessions: Session[] }>("/sessions").then((r) => r.sessions),
  deleteSession: (id: string) => request(`/sessions/${id}`, "DELETE"),
  sessionMessages: (id: string, start: number, end: number) =>
    request<{ total: number; messages: { ts: number; time: string; username: string; text: string }[] }>(
      `/sessions/${id}/messages?start=${start}&end=${end}&limit=2000`),
  run: (session_id: string) => request<Job>("/analyze/run", "POST", { session_id }),
  job: (id: string) => request<Job>(`/analyze/jobs/${id}`),
  candidates: (analysisId?: string | null, sort = "score", minScore = 0) =>
    request<{ analysis: Analysis | null; candidates: Candidate[] }>(
      `/candidates?${new URLSearchParams({ sort, min_score: String(minScore), ...(analysisId ? { analysis_id: analysisId } : {}) })}`),
  createClip: (candidateId: string) => request<Clip>(`/candidates/${candidateId}/clip`, "POST"),
  monitor: () => request<MonitorStatus>("/monitor"),
  saveMonitor: (config: MonitorConfig) => request<MonitorStatus>("/monitor", "PUT", config),
  clips: () => request<{ clips: Candidate[] }>("/clips").then((r) => r.clips),
  settings: () => request<{ settings: DetectionSettings; defaults: DetectionSettings }>("/settings"),
  saveSettings: (s: DetectionSettings) => request<{ settings: DetectionSettings }>("/settings", "PUT", s),
  exportUrl: (kind: "json" | "csv", analysisId: string, sort: string, minScore: number) =>
    `/api/export/${kind}?${new URLSearchParams({ analysis_id: analysisId, sort, min_score: String(minScore) })}`,
};

/** XHR rather than fetch, because fetch cannot report upload progress. */
export function uploadChat(file: File, onProgress: (fraction: number) => void): Promise<ImportResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/analyze/upload");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let body: unknown = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON error page */ }
      if (xhr.status >= 200 && xhr.status < 300 && body) resolve(body as ImportResponse);
      else reject(new Error(errorText(body, xhr.status)));
    };
    xhr.onerror = () => reject(new Error("Upload failed. Is the backend running?"));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

export async function waitForJob(job: Job, onProgress: (fraction: number) => void): Promise<string> {
  let current = job;
  while (current.status === "queued" || current.status === "running") {
    onProgress(current.progress);
    await new Promise((r) => setTimeout(r, 300));
    current = await api.job(job.id);
  }
  if (current.status === "failed" || !current.analysis_id) throw new Error(current.error ?? "Analysis failed.");
  onProgress(1);
  return current.analysis_id;
}
