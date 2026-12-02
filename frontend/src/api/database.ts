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
