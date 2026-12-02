import { apiRequest } from "./client";
import type {
  ConfirmQueryRequest,
  QueryRequest,
  QueryResponse,
} from "../types/api";

export function executeNaturalQuery(payload: QueryRequest): Promise<QueryResponse> {
  return apiRequest<QueryResponse>("/query/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function confirmPendingQuery(
  payload: ConfirmQueryRequest,
): Promise<QueryResponse> {
  return apiRequest<QueryResponse>("/query/confirm", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
