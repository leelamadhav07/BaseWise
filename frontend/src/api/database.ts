import { apiRequest } from "./client";
import type {
  DatabaseConnectionRequest,
  DatabaseConnectionResponse,
  DatabaseStatusResponse,
} from "../types/api";

export function getDatabaseStatus(): Promise<DatabaseStatusResponse> {
  return apiRequest<DatabaseStatusResponse>("/database/status", {
    method: "GET",
  });
}

export function connectDatabase(
  payload: DatabaseConnectionRequest = {},
): Promise<DatabaseConnectionResponse> {
  return apiRequest<DatabaseConnectionResponse>("/database/connect", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function disconnectDatabase(): Promise<DatabaseConnectionResponse> {
  return apiRequest<DatabaseConnectionResponse>("/database/disconnect", {
    method: "POST",
  });
}

export interface SupabaseStatusResponse {
  configured: boolean;
  connected: boolean;
}

export interface SupabaseProject {
  id: string;
  name: string;
  region?: string | null;
  status?: string | null;
}

export interface SupabaseConnectResponse {
  success: boolean;
  message: string;
  database: string;
  provider: "supabase";
  mode: "oauth";
}

export function startSupabaseOAuth(): Promise<{
  provider: string;
  authorization_url: string;
  state: string;
}> {
  return apiRequest<{ provider: string; authorization_url: string; state: string }>(
    "/integrations/supabase/connect",
    {
      method: "GET",
    },
  );
}

export function getSupabaseStatus(): Promise<SupabaseStatusResponse> {
  return apiRequest<SupabaseStatusResponse>("/integrations/supabase/status", {
    method: "GET",
  });
}

export function disconnectSupabaseOAuth(): Promise<{
  connected: boolean;
  provider: string;
}> {
  return apiRequest<{ connected: boolean; provider: string }>(
    "/integrations/supabase/disconnect",
    {
      method: "POST",
    },
  );
}

export function listSupabaseProjects(): Promise<{ projects: SupabaseProject[] }> {
  return apiRequest<{ projects: SupabaseProject[] }>("/integrations/supabase/projects", {
    method: "GET",
  });
}

export function connectSupabaseProject(
  projectRef: string,
  projectName?: string,
): Promise<SupabaseConnectResponse> {
  const qs = projectName ? `?name=${encodeURIComponent(projectName)}` : "";
  return apiRequest<SupabaseConnectResponse>(
    `/integrations/supabase/projects/${encodeURIComponent(projectRef)}/connect${qs}`,
    {
      method: "POST",
    },
  );
}
