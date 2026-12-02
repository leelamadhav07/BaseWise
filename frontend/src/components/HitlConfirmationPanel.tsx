import { CheckCircle2, Loader2, ShieldAlert, XCircle } from "lucide-react";
import type { QueryResponse } from "../types/api";
import { SqlCodeViewer } from "./SqlCodeViewer";

interface HitlConfirmationPanelProps {
  response: QueryResponse;
  isConfirming: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function HitlConfirmationPanel({
  response,
  isConfirming,
  onConfirm,
  onCancel,
}: HitlConfirmationPanelProps) {
  const isHigh = response.risk_level === "high";
  const bannerClasses = isHigh
    ? "border-rose-300 bg-rose-50/80"
    : "border-amber-300 bg-amber-50/80";
  const badgeClasses = isHigh
    ? "border-rose-300 bg-rose-100 text-rose-800"
    : "border-amber-300 bg-amber-100 text-amber-800";

  return (
    <div className={`space-y-4 rounded-lg border p-4 shadow-xs ${bannerClasses}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <ShieldAlert
            className={`mt-0.5 h-5 w-5 shrink-0 ${isHigh ? "text-rose-600" : "text-amber-600"}`}
            strokeWidth={1.75}
          />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Mutation Approval Required (Dry-Run Rolled Back)
            </h3>
            <p className="mt-0.5 text-xs text-slate-700">{response.message}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
          <span className={`rounded border px-2 py-0.5 font-semibold uppercase ${badgeClasses}`}>
            {response.risk_level || "medium"} · {response.risk_score ?? "-"}/100
          </span>
          {response.estimated_rows_affected !== undefined && (
            <span className="rounded border border-slate-300 bg-white px-2 py-0.5 font-medium text-slate-800">
              Est. {response.estimated_rows_affected} row(s) affected
            </span>
          )}
        </div>
      </div>

      {response.risk_reasons && response.risk_reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-xs text-slate-700">
          {response.risk_reasons.map((reason, idx) => (
            <li key={idx}>{reason}</li>
          ))}
        </ul>
      )}

      <SqlCodeViewer
        sql={response.sql}
        safe={response.safe}
        riskScore={response.risk_score}
        riskLevel={response.risk_level}
        label="Pending Mutation SQL"
      />

      <div className="flex flex-wrap items-center justify-end gap-2.5 pt-1">
        <button
          type="button"
          onClick={onCancel}
          disabled={isConfirming}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-50"
        >
          <XCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
          <span>Cancel</span>
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isConfirming}
          className="inline-flex items-center gap-1.5 rounded-md bg-[#0284C7] px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#0369A1] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-50"
        >
          {isConfirming ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
              <span>Committing...</span>
            </>
          ) : (
            <>
              <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Approve &amp; Commit</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
}
