import type {
  CompanyTimelineResponse,
  JobStatusResponse,
  MetaResponse,
  SessionResponse,
  SubmitMessageResponse,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export function buildApiUrl(path: string) {
  return `${API_BASE}${path}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let detail: unknown = response.statusText;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      detail = payload.detail ?? detail;
    } catch (error) {
      void error;
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }

  return (await response.json()) as T;
}

export function fetchMeta() {
  return requestJson<MetaResponse>("/api/meta");
}

export function createSession() {
  return requestJson<SessionResponse>("/api/sessions", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function fetchSession(sessionId: string) {
  return requestJson<SessionResponse>(`/api/sessions/${sessionId}`);
}

export function submitMessage(sessionId: string, content: string) {
  return requestJson<SubmitMessageResponse>(`/api/sessions/${sessionId}/messages`, {
    method: "POST",
    body: JSON.stringify({ content }),
  });
}

export function fetchJobStatus(sessionId: string, jobId: string) {
  return requestJson<JobStatusResponse>(`/api/sessions/${sessionId}/jobs/${jobId}`);
}

export function fetchCompanyTimeline(companyName: string) {
  const searchParams = new URLSearchParams({
    company_name: companyName,
  });
  return requestJson<CompanyTimelineResponse>(`/api/company-timeline?${searchParams.toString()}`);
}
