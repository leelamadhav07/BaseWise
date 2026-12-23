import { apiRequest } from "./client";
import type {
  ChangePasswordRequest,
  LoginRequest,
  LogoutRequest,
  RefreshRequest,
  RegisterRequest,
  TokenResponse,
  UserResponse,
} from "../types/api";

export function registerUser(payload: RegisterRequest): Promise<UserResponse> {
  return apiRequest<UserResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
    skipAuth: true,
    skipRefresh: true,
  });
}

export function loginUser(payload: LoginRequest): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
    skipAuth: true,
    skipRefresh: true,
  });
}

export function refreshSession(payload: RefreshRequest): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/refresh", {
    method: "POST",
    body: JSON.stringify(payload),
    skipAuth: true,
    skipRefresh: true,
  });
}

export function logoutUser(payload: LogoutRequest): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/auth/logout", {
    method: "POST",
    body: JSON.stringify(payload),
    skipAuth: true,
    skipRefresh: true,
  });
}

export function fetchCurrentUser(): Promise<UserResponse> {
  return apiRequest<UserResponse>("/auth/me", { method: "GET" });
}

export interface OAuthProvidersStatus {
  google: boolean;
  github: boolean;
  supabase: boolean;
}

export function fetchOAuthProviders(): Promise<OAuthProvidersStatus> {
  return apiRequest<OAuthProvidersStatus>("/auth/oauth/providers", {
    method: "GET",
    skipAuth: true,
    skipRefresh: true,
  });
}

export function startOAuthFlow(
  provider: "google" | "github",
): Promise<{ provider: string; authorization_url: string; state: string }> {
  return apiRequest<{ provider: string; authorization_url: string; state: string }>(
    `/auth/oauth/${provider}/login`,
    {
      method: "GET",
      skipAuth: true,
      skipRefresh: true,
    },
  );
}

export function changePassword(
  payload: ChangePasswordRequest,
): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/auth/change-password", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
