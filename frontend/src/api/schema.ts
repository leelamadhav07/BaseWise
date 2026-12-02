import { apiRequest } from "./client";
import type { SchemaResponse } from "../types/api";

export function fetchSchema(): Promise<SchemaResponse> {
  return apiRequest<SchemaResponse>("/schema/", { method: "GET" });
}

export function refreshSchema(): Promise<SchemaResponse> {
  return apiRequest<SchemaResponse>("/schema/refresh", { method: "POST" });
}
