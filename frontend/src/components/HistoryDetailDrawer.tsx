import { Download, Loader2, Play, Trash2, X } from "lucide-react";
import type { HistoryEntryDetail, HistoryExportFormat } from "../types/api";
import { ResultsDataGrid } from "./ResultsDataGrid";
import { SqlCodeViewer } from "./SqlCodeViewer";

interface HistoryDetailDrawerProps {
  entry: HistoryEntryDetail | null;
  isConnected: boolean;
  isLoading: boolean;
  isBusy: boolean;
  onClose: () => void;
  onRerun: (entryId: number) => void;
  onExport: (entryId: number, format: HistoryExportFormat) => void;
  onDelete: (entryId: number) => void;
}

export function HistoryDetailDrawer({
  entry,
  isConnected,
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
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/50 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="History entry details"
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#E5E5E5] bg-[#FFFBF7] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#E5E5E5] bg-white px-5 py-4">
          <div>
            <h2 className="font-display text-[16px] font-medium text-[#151515]">
              {entry ? `Query #${entry.id}` : "Loading Entry..."}
            </h2>
            {entry && (
              <p className="font-mono text-[12px] text-slate-500">
                {new Date(entry.created_at).toLocaleString()} · status: {entry.status}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="btn-tactile rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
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
              className="btn-tactile inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-[13px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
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
                    className="btn-prisma-secondary inline-flex items-center gap-1.5 px-3.5 py-2 text-[13px]"
                  >
                    <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>Export CSV</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onExport(entry.id, "json")}
                    disabled={isBusy}
                    className="btn-prisma-secondary inline-flex items-center gap-1.5 px-3.5 py-2 text-[13px]"
                  >
                    <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>Export JSON</span>
                  </button>
                </>
              )}

              <button
                type="button"
                onClick={() => onRerun(entry.id)}
                disabled={!isConnected || isBusy}
                title={
                  isConnected
                    ? "Re-run in Workspace"
                    : "Connect a database first to execute or re-run queries."
                }
                className="btn-prisma-primary inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] shadow-[0_6px_18px_-6px_rgba(245,158,11,0.3)]"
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
