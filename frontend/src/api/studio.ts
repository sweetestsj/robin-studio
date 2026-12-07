import type { StudioSession, VerticalId } from "../types/studio";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") || "";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let detail = `요청에 실패했어요 (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // keep default Korean message
    }
    throw new ApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

export interface AuthStatus {
  required: boolean;
  authenticated: boolean;
}

export function getAuthStatus(): Promise<AuthStatus> {
  return request<AuthStatus>("/api/auth/status");
}

export function loginWithPasscode(code: string): Promise<AuthStatus> {
  return request<AuthStatus>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}

export function logoutPasscode(): Promise<AuthStatus> {
  return request<AuthStatus>("/api/auth/logout", {
    method: "POST",
  });
}

export function createSession(
  vertical: VerticalId,
  prompt: string,
  options?: Record<string, unknown>,
): Promise<StudioSession> {
  return request<StudioSession>("/api/sessions", {
    method: "POST",
    body: JSON.stringify({ vertical, prompt, options: options ?? {} }),
  });
}

export function listSessions(vertical?: VerticalId): Promise<StudioSession[]> {
  const qs = vertical ? `?vertical=${encodeURIComponent(vertical)}` : "";
  return request<StudioSession[]>(`/api/sessions${qs}`);
}

export function getSession(sessionId: string): Promise<StudioSession> {
  return request<StudioSession>(`/api/sessions/${encodeURIComponent(sessionId)}`);
}

export function submitFeedback(sessionId: string, feedback: string): Promise<StudioSession> {
  return request<StudioSession>(`/api/sessions/${encodeURIComponent(sessionId)}/feedback`, {
    method: "POST",
    body: JSON.stringify({ feedback }),
  });
}

export function resetSession(sessionId: string): Promise<StudioSession> {
  return request<StudioSession>(`/api/sessions/${encodeURIComponent(sessionId)}/reset`, {
    method: "POST",
  });
}
