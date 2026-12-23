import type { TokenResponse, UserResponse } from "../types/api";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const ACCESS_TOKEN_KEY = "basewise_access_token";
const REFRESH_TOKEN_KEY = "basewise_refresh_token";
const USER_STORAGE_KEY = "basewise_user";

export class ApiError extends Error {
  status: number;
  retryAfter?: string;

  constructor(message: string, status: number, retryAfter?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

export function getStoredAccessToken(): string | null {
  return localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getStoredRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function getStoredUser(): UserResponse | null {
  const raw = localStorage.getItem(USER_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserResponse;
  } catch {
    return null;
  }
}

export function saveAuthSession(tokens: TokenResponse): void {
  localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
  localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(tokens.user));
}

export function saveAuthTokens(accessToken: string, refreshToken: string): void {
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
  localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
}

export function saveStoredUser(user: UserResponse): void {
  localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
}

export function clearAuthSession(): void {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
  localStorage.removeItem(USER_STORAGE_KEY);
}

type SessionExpiredHandler = () => void;
let sessionExpiredHandler: SessionExpiredHandler | null = null;

export function setSessionExpiredHandler(handler: SessionExpiredHandler | null): void {
  sessionExpiredHandler = handler;
}

let inflightRefresh: Promise<string | null> | null = null;

async function extractErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as {
      detail?: string | Array<{ msg?: string; loc?: unknown[] }>;
    };
    if (typeof data?.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      return data.detail
        .map((item) => item.msg || "Validation error")
        .join("; ");
    }
  } catch {
    // Non-JSON error body
  }
  return response.statusText || `Request failed (${response.status})`;
}

async function performSilentRefresh(): Promise<string | null> {
  const refreshToken = getStoredRefreshToken();
  if (!refreshToken) {
    return null;
  }

  try {
    const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });

    if (!response.ok) {
      return null;
    }

    const tokens = (await response.json()) as TokenResponse;
    saveAuthSession(tokens);
    return tokens.access_token;
  } catch {
    return null;
  }
}

export async function refreshAccessTokenSingleFlight(): Promise<string | null> {
  if (!inflightRefresh) {
    inflightRefresh = performSilentRefresh().finally(() => {
      inflightRefresh = null;
    });
  }
  return inflightRefresh;
}

interface RequestOptions extends RequestInit {
  skipAuth?: boolean;
  skipRefresh?: boolean;
}

async function executeFetch(path: string, options: RequestOptions = {}): Promise<Response> {
  const { skipAuth = false, skipRefresh = false, headers, ...rest } = options;

  const buildHeaders = (token: string | null): Headers => {
    const merged = new Headers(headers);
    if (!merged.has("Content-Type") && rest.body && typeof rest.body === "string") {
      merged.set("Content-Type", "application/json");
    }
    if (!skipAuth && token) {
      merged.set("Authorization", `Bearer ${token}`);
    }
    return merged;
  };

  let response = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    headers: buildHeaders(getStoredAccessToken()),
  });

  if (response.status === 401 && !skipAuth && !skipRefresh) {
    const nextToken = await refreshAccessTokenSingleFlight();
    if (nextToken) {
      response = await fetch(`${API_BASE_URL}${path}`, {
        ...rest,
        headers: buildHeaders(nextToken),
      });
    } else {
      clearAuthSession();
      sessionExpiredHandler?.();
      throw new ApiError("Session expired. Please sign in again.", 401);
    }
  }

  if (!response.ok) {
    const message = await extractErrorMessage(response);
    const retryAfter = response.headers.get("Retry-After") ?? undefined;
    if (response.status === 401 && !skipAuth) {
      clearAuthSession();
      sessionExpiredHandler?.();
    }
    throw new ApiError(message, response.status, retryAfter);
  }

  return response;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await executeFetch(path, options);
  return (await response.json()) as T;
}

export async function apiDownload(
  path: string,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  const response = await executeFetch(path, { method: "GET" });
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  return {
    blob,
    filename: match?.[1] || fallbackFilename,
  };
}
