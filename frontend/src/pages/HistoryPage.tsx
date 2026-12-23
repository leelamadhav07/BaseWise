import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  Eye,
  Play,
  Search,
  Trash2,
} from "lucide-react";
import type { WorkbenchOutletContext } from "../components/WorkbenchLayout";
import { ApiError } from "../api/client";
import {
  deleteHistoryEntry,
  downloadHistoryExport,
  getHistoryEntry,
  listHistory,
  rerunHistoryEntry,
} from "../api/history";
import { HistoryDetailDrawer } from "../components/HistoryDetailDrawer";
import { useDatabase } from "../context/DatabaseContext";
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

type ConfidenceLevel = "high" | "medium" | "low";

function confidenceForStatus(status: string): ConfidenceLevel {
  switch (status) {
    case "executed":
    case "confirmed":
      return "high";
    case "confirmation_required":
      return "medium";
    case "blocked":
    case "error":
      return "low";
    default:
      return "medium";
  }
}

function confidenceBadgeClasses(level: ConfidenceLevel): string {
  switch (level) {
    case "high":
      return "border-[#00BBCB]/30 bg-[#00BBCB]/10 text-[#0E7490]";
    case "medium":
      return "border-amber-200 bg-amber-50 text-amber-800";
    default:
      return "border-rose-200 bg-rose-50 text-rose-700";
  }
}

function queryType(sql?: string | null): string {
  if (!sql) return "QUERY";
  const match = sql.trim().match(/^[A-Za-z]+/);
  if (!match) return "QUERY";
  const keyword = match[0].toUpperCase();
  if (keyword === "WITH") return "CTE";
  if (keyword === "SELECT" || keyword === "UNION") return "READ";
  return keyword;
}

function queryTypeBadgeClasses(type: string): string {
  if (type === "DELETE") return "border-rose-200 bg-rose-50 text-rose-700";
  if (type === "UPDATE" || type === "INSERT") {
    return "border-amber-200 bg-amber-50 text-amber-800";
  }
  if (type === "READ" || type === "CTE") {
    return "border-[#00BBCB]/30 bg-[#00BBCB]/10 text-[#0E7490]";
  }
  return "border-slate-200 bg-slate-50 text-slate-700";
}

export function HistoryPage() {
  const navigate = useNavigate();
  const { openConnectModal } = useOutletContext<WorkbenchOutletContext>();
  const { isConnected } = useDatabase();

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
    if (!isConnected) {
      setError("Connect a database first to execute or re-run queries.");
      return;
    }
    setActionBusy(true);
    setError(null);
    try {
      const rerunResponse = await rerunHistoryEntry(entryId);
      setSelectedEntry(null);
      navigate("/workspace", { state: { rerunResponse } });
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
          <h1 className="type-workbench-title">Query History</h1>
          <p className="mt-1 text-[15px] leading-[1.6] text-[#646567]">
            Per-user persisted execution log with safe re-runs and sanitized CSV/JSON exports.
          </p>
        </div>
        <span className="rounded-full border border-[#F3E2CE] bg-[#FFF7ED] px-3 py-1 font-mono text-[12px] font-medium text-[#151515] tabular-nums">
          {total} {total === 1 ? "entry" : "entries"}
        </span>
      </div>

      {/* Filters */}
      <form
        onSubmit={handleSearchSubmit}
        className="flex flex-col gap-3 rounded-2xl border border-[#E5E5E5] bg-white p-3.5 shadow-[0_6px_24px_-12px_rgba(245,158,11,0.16)] sm:flex-row sm:items-center"
      >
        <div className="relative flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#646567]"
            strokeWidth={1.75}
          />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search questions, SQL, or answers..."
            className="h-10 w-full rounded-lg border border-[#DBDBDB] bg-white pr-3 pl-10 text-[14px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#00BBCB] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/25"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => {
            setOffset(0);
            setStatusFilter(e.target.value);
          }}
          aria-label="Filter by status"
          className="h-10 rounded-lg border border-[#DBDBDB] bg-white px-3.5 text-[14px] font-medium text-[#151515] focus:border-[#00BBCB] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/25"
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
          className="btn-prisma-primary h-10 rounded-full px-5 text-[14px] shadow-[0_6px_18px_-6px_rgba(245,158,11,0.3)]"
        >
          Search
        </button>
      </form>

      {!isConnected && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#F3E2CE] bg-gradient-to-r from-[#FFF5EB] via-[#FDF9F3] to-[#F4F7F7] px-4 py-3 text-[14px] text-[#3A3B3C]">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 shrink-0 text-[#F59E0B]" strokeWidth={1.75} />
            <span>Connect a database first to execute or re-run queries.</span>
          </div>
          <button
            type="button"
            onClick={openConnectModal}
            className="btn-prisma-primary rounded-full px-4 py-1.5 text-[13px] shadow-[0_6px_18px_-6px_rgba(245,158,11,0.3)]"
          >
            Connect Database
          </button>
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-[14px] text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" strokeWidth={1.75} />
          <span>{error}</span>
        </div>
      )}

      {/* History Table */}
      <div className="surface-hairline overflow-hidden rounded-2xl">
        {isLoading ? (
          <div className="animate-pulse divide-y divide-[#F0F0F0]" aria-busy="true">
            {[0, 1, 2, 3].map((index) => (
              <div key={index} className="flex items-center gap-4 px-4 py-4">
                <div className="h-3 w-1/3 rounded bg-[#F0F0F0]" />
                <div className="h-5 w-16 rounded bg-[#F4F7F7]" />
                <div className="h-5 w-20 rounded bg-[#F4F7F7]" />
                <div className="ml-auto h-3 w-24 rounded bg-[#F0F0F0]" />
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="px-5 py-12 text-center text-[15px] text-[#646567]">
            No history entries match your current filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full border-collapse text-left text-[13px]">
              <thead className="border-b border-[#E5E5E5] bg-[#FFFBF7] text-[12px] font-medium tracking-wider text-[#646567] uppercase">
                <tr>
                  <th className="px-4 py-2.5">Question &amp; SQL</th>
                  <th className="px-3 py-2.5">Type</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Confidence</th>
                  <th className="px-3 py-2.5 text-right">Rows</th>
                  <th className="px-3 py-2.5 text-right">Time</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((item) => (
                  <tr key={item.id} className="transition-colors hover:bg-[#F4F7F7]">
                    <td className="max-w-md px-4 py-3">
                      <button
                        type="button"
                        onClick={() => void handleOpenDetail(item.id)}
                        className="block text-left text-[14px] font-medium text-[#151515] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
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
                        className={`inline-flex rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${queryTypeBadgeClasses(queryType(item.sql))}`}
                      >
                        {queryType(item.sql)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <span
                        className={`inline-flex rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${statusBadgeClasses(item.status)}`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <span
                        className={`inline-flex rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${confidenceBadgeClasses(confidenceForStatus(item.status))}`}
                      >
                        {confidenceForStatus(item.status)}
                      </span>
                      <div className="mt-0.5 font-mono text-[10px] text-[#646567] tabular-nums">
                        risk {item.risk_level ?? "-"}
                        {item.risk_score !== null && item.risk_score !== undefined
                          ? ` (${item.risk_score})`
                          : ""}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-[11px] text-slate-700 tabular-nums">
                      {item.rows_affected ?? item.row_count ?? "-"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-[11px] text-slate-500 tabular-nums">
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
                          disabled={!isConnected || actionBusy}
                          title={
                            isConnected
                              ? "Re-run query"
                              : "Connect a database first to execute or re-run queries."
                          }
                          aria-label={`Re-run query ${item.id}`}
                          className="rounded-lg p-1.5 text-[#151515] hover:bg-[#F5F5F5] disabled:cursor-not-allowed disabled:opacity-40"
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
        <div className="flex items-center justify-between border-t border-[#E5E5E5] bg-[#FFFBF7] px-4 py-3 text-[13px] text-[#646567]">
          <span className="font-mono text-[12px] tabular-nums">
            Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + items.length, total)} of{" "}
            {total}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
              disabled={offset === 0 || isLoading}
              className="btn-prisma-secondary inline-flex items-center gap-1 px-3 py-1.5 text-[13px]"
            >
              <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Prev</span>
            </button>
            <button
              type="button"
              onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
              disabled={!hasMore || isLoading}
              className="btn-prisma-secondary inline-flex items-center gap-1 px-3 py-1.5 text-[13px]"
            >
              <span>Next</span>
              <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      </div>

      <HistoryDetailDrawer
        entry={selectedEntry}
        isConnected={isConnected}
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
