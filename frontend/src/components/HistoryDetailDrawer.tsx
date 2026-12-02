import { Download, Loader2, Play, Trash2, X } from "lucide-react";
import type { HistoryEntryDetail, HistoryExportFormat } from "../types/api";
import { ResultsDataGrid } from "./ResultsDataGrid";
import { SqlCodeViewer } from "./SqlCodeViewer";

interface HistoryDetailDrawerProps {
  entry: HistoryEntryDetail | null;
  isLoading: boolean;
  isBusy: boolean;
  onClose: () => void;
  onRerun: (entryId: number) => void;
  onExport: (entryId: number, format: HistoryExportFormat) => void;
  onDelete: (entryId: number) => void;
}

export function HistoryDetailDrawer({
  entry,
  isLoading,
  isBusy,
  onClose,
  onRerun,
  onExport,
  onDelete,
}: HistoryDetailDrawerProps) {
  if (!entry && !isLoading) return null;

  const hasRows = Boolean(entry?.result_preview?.rows && entry.result_preview.rows.length > 0);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/50"
      role="dialog"
      aria-modal="true"
      aria-label="History entry details"
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#E2E8F0] bg-[#F8FAFC] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] bg-white px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              {entry ? `Query #${entry.id}` : "Loading Entry..."}
            </h2>
            {entry && (
              <p className="font-mono text-[11px] text-slate-500">
                {new Date(entry.created_at).toLocaleString()} · status: {entry.status}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]"
            aria-label="Close detail drawer"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {isLoading || !entry ? (
            <div className="flex items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white p-6 text-sm text-slate-600">
              <Loader2 className="h-4 w-4 animate-spin text-[#0284C7]" strokeWidth={1.75} />
              <span>Loading query details...</span>
            </div>
          ) : (
            <>
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
                  Natural-Language Prompt
                </div>
                <p className="mt-1 text-sm font-medium text-slate-900">{entry.question}</p>
                {entry.message && (
                  <p className="mt-2 text-xs text-slate-500">{entry.message}</p>
                )}
              </div>

              {entry.answer && (
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                  <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
                    Answer Summary
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-slate-800">{entry.answer}</p>
                </div>
              )}

              {entry.sql && (
                <SqlCodeViewer
                  sql={entry.sql}
                  safe={entry.safe}
                  riskScore={entry.risk_score}
                  riskLevel={entry.risk_level}
                  label="Recorded SQL"
                />
              )}

              {entry.result_preview && (
                <ResultsDataGrid result={entry.result_preview} title="Saved Result Preview" />
              )}
            </>
          )}
        </div>

        {entry && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] bg-white px-5 py-3">
            <button
              type="button"
              onClick={() => onDelete(entry.id)}
              disabled={isBusy}
              className="inline-flex items-center gap-1.5 rounded-md border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Delete</span>
            </button>

            <div className="flex flex-wrap items-center gap-2">
              {hasRows && (
                <>
                  <button
                    type="button"
                    onClick={() => onExport(entry.id, "csv")}
                    disabled={isBusy}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>Export CSV</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onExport(entry.id, "json")}
                    disabled={isBusy}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>Export JSON</span>
                  </button>
                </>
              )}

              <button
                type="button"
                onClick={() => onRerun(entry.id)}
                disabled={isBusy}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0284C7] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#0369A1] disabled:opacity-50"
              >
                {isBusy ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                ) : (
                  <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                )}
                <span>Re-run in Workspace</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
