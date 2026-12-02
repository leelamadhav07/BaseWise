import { apiDownload, apiRequest } from "./client";
import type {
  DeleteHistoryResponse,
  HistoryEntryDetail,
  HistoryExportFormat,
  HistoryListResponse,
  QueryResponse,
} from "../types/api";

export interface ListHistoryParams {
  limit?: number;
  offset?: number;
  search?: string;
  status?: string;
}

export function listHistory(
  params: ListHistoryParams = {},
): Promise<HistoryListResponse> {
  const searchParams = new URLSearchParams();
  if (params.limit !== undefined) searchParams.set("limit", String(params.limit));
  if (params.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params.search && params.search.trim()) {
    searchParams.set("search", params.search.trim());
  }
  if (params.status && params.status.trim()) {
    searchParams.set("status", params.status.trim());
  }
  const qs = searchParams.toString();
  return apiRequest<HistoryListResponse>(`/history/${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
}

export function getHistoryEntry(entryId: number): Promise<HistoryEntryDetail> {
  return apiRequest<HistoryEntryDetail>(`/history/${entryId}`, {
    method: "GET",
  });
}

export function deleteHistoryEntry(
  entryId: number,
): Promise<DeleteHistoryResponse> {
  return apiRequest<DeleteHistoryResponse>(`/history/${entryId}`, {
    method: "DELETE",
  });
}

export function rerunHistoryEntry(entryId: number): Promise<QueryResponse> {
  return apiRequest<QueryResponse>(`/history/${entryId}/rerun`, {
    method: "POST",
  });
}

export async function downloadHistoryExport(
  entryId: number,
  format: HistoryExportFormat,
): Promise<void> {
  const { blob, filename } = await apiDownload(
    `/history/${entryId}/export?format=${format}`,
    `basewise_query_${entryId}.${format}`,
  );
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
