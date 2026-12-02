import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  Loader2,
  Play,
  Search,
  Trash2,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  deleteHistoryEntry,
  downloadHistoryExport,
  getHistoryEntry,
  listHistory,
  rerunHistoryEntry,
} from "../api/history";
import { HistoryDetailDrawer } from "../components/HistoryDetailDrawer";
import type {
  HistoryEntryDetail,
  HistoryEntrySummary,
  HistoryExportFormat,
} from "../types/api";

const PAGE_LIMIT = 15;

function statusBadgeClasses(status: string): string {
  switch (status) {
    case "executed":
    case "confirmed":
      return "border-emerald-200 bg-emerald-50 text-emerald-700";
    case "confirmation_required":
      return "border-amber-200 bg-amber-50 text-amber-800";
    case "blocked":
    case "error":
      return "border-rose-200 bg-rose-50 text-rose-700";
    default:
      return "border-slate-200 bg-slate-50 text-slate-700";
  }
}

export function HistoryPage() {
  const navigate = useNavigate();

  const [items, setItems] = useState<HistoryEntrySummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);

  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedEntry, setSelectedEntry] = useState<HistoryEntryDetail | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  const loadHistory = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await listHistory({
        limit: PAGE_LIMIT,
        offset,
        search: appliedSearch || undefined,
        status: statusFilter || undefined,
      });
      setItems(data.items);
      setTotal(data.total);
      setHasMore(data.has_more);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load query history.",
      );
    } finally {
      setIsLoading(false);
    }
  }, [offset, appliedSearch, statusFilter]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleSearchSubmit = (event: FormEvent) => {
    event.preventDefault();
    setOffset(0);
    setAppliedSearch(searchInput.trim());
  };

  const handleOpenDetail = async (entryId: number) => {
    setDrawerLoading(true);
    setSelectedEntry(null);
    try {
      const detail = await getHistoryEntry(entryId);
      setSelectedEntry(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load entry details.");
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleRerun = async (entryId: number) => {
    setActionBusy(true);
    setError(null);
    try {
      const rerunResponse = await rerunHistoryEntry(entryId);
      setSelectedEntry(null);
      navigate("/", { state: { rerunResponse } });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to re-run query.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleExport = async (entryId: number, format: HistoryExportFormat) => {
    setActionBusy(true);
    setError(null);
    try {
      await downloadHistoryExport(entryId, format);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to export ${format.toUpperCase()}.`);
    } finally {
      setActionBusy(false);
    }
  };

  const handleDelete = async (entryId: number) => {
    setActionBusy(true);
    setError(null);
    try {
      await deleteHistoryEntry(entryId);
      if (selectedEntry?.id === entryId) {
        setSelectedEntry(null);
      }
      await loadHistory();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete history entry.");
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-900">
            Query History
          </h1>
          <p className="text-xs text-slate-500">
            Per-user persisted execution log with safe re-runs and sanitized CSV/JSON exports.
          </p>
        </div>
        <span className="rounded border border-[#E2E8F0] bg-white px-2.5 py-1 font-mono text-xs text-slate-600 tabular-nums">
          {total} {total === 1 ? "entry" : "entries"}
        </span>
      </div>

      {/* Filters */}
      <form
        onSubmit={handleSearchSubmit}
        className="flex flex-col gap-2.5 rounded-lg border border-[#E2E8F0] bg-white p-3 shadow-xs sm:flex-row sm:items-center"
      >
        <div className="relative flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
            strokeWidth={1.75}
          />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search questions, SQL, or answers..."
            className="w-full rounded-md border border-[#E2E8F0] bg-white py-1.5 pr-3 pl-8 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#0EA5E9] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]/30"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => {
            setOffset(0);
            setStatusFilter(e.target.value);
          }}
          aria-label="Filter by status"
          className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-[#0EA5E9] focus:outline-none"
        >
          <option value="">All statuses</option>
          <option value="executed">executed</option>
          <option value="confirmed">confirmed</option>
          <option value="confirmation_required">confirmation_required</option>
          <option value="blocked">blocked</option>
          <option value="error">error</option>
        </select>

        <button
          type="submit"
          className="rounded-md bg-[#0284C7] px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-[#0369A1]"
        >
          Search
        </button>
      </form>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" strokeWidth={1.75} />
          <span>{error}</span>
        </div>
      )}

      {/* History Table */}
      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-xs">
        {isLoading ? (
          <div className="flex items-center gap-2 px-4 py-10 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-[#0284C7]" strokeWidth={1.75} />
            <span>Loading query history...</span>
          </div>
        ) : items.length === 0 ? (
          <div className="px-4 py-10 text-center text-sm text-slate-500">
            No history entries match your current filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full border-collapse text-left text-xs">
              <thead className="border-b border-[#E2E8F0] bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-600 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Question &amp; SQL</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Risk</th>
                  <th className="px-3 py-2.5 text-right">Rows</th>
                  <th className="px-3 py-2.5">Time</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50/80">
                    <td className="max-w-md px-4 py-3">
                      <button
                        type="button"
                        onClick={() => void handleOpenDetail(item.id)}
                        className="block text-left font-medium text-slate-900 hover:text-[#0284C7]"
                      >
                        {item.question}
                      </button>
                      {item.sql && (
                        <div className="mt-1 truncate font-mono text-[11px] text-slate-500">
                          {item.sql}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <span
                        className={`inline-block rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${statusBadgeClasses(item.status)}`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11px] text-slate-600 tabular-nums">
                      {item.risk_level ?? "-"}
                      {item.risk_score !== null && item.risk_score !== undefined
                        ? ` (${item.risk_score})`
                        : ""}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-[11px] text-slate-700 tabular-nums">
                      {item.rows_affected ?? item.row_count ?? "-"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11px] text-slate-500">
                      {new Date(item.created_at).toLocaleDateString()}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => void handleOpenDetail(item.id)}
                          title="Inspect details"
                          aria-label={`Inspect query ${item.id}`}
                          className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                        >
                          <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRerun(item.id)}
                          disabled={actionBusy}
                          title="Re-run query"
                          aria-label={`Re-run query ${item.id}`}
                          className="rounded p-1.5 text-sky-600 hover:bg-sky-50 disabled:opacity-40"
                        >
                          <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                        </button>
                        {(item.row_count ?? 0) > 0 && (
                          <button
                            type="button"
                            onClick={() => void handleExport(item.id, "csv")}
                            disabled={actionBusy}
                            title="Export CSV"
                            aria-label={`Export CSV for query ${item.id}`}
                            className="rounded p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                          >
                            <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleDelete(item.id)}
                          disabled={actionBusy}
                          title="Delete entry"
                          aria-label={`Delete query ${item.id}`}
                          className="rounded p-1.5 text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                        >
                          <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Controls */}
        <div className="flex items-center justify-between border-t border-[#E2E8F0] bg-slate-50/70 px-4 py-2.5 text-xs text-slate-600">
          <span className="font-mono text-[11px] tabular-nums">
            Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + items.length, total)} of{" "}
            {total}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
              disabled={offset === 0 || isLoading}
              className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Prev</span>
            </button>
            <button
              type="button"
              onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
              disabled={!hasMore || isLoading}
              className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <span>Next</span>
              <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      </div>

      <HistoryDetailDrawer
        entry={selectedEntry}
        isLoading={drawerLoading}
        isBusy={actionBusy}
        onClose={() => setSelectedEntry(null)}
        onRerun={(id) => void handleRerun(id)}
        onExport={(id, fmt) => void handleExport(id, fmt)}
        onDelete={(id) => void handleDelete(id)}
      />
    </div>
  );
}
