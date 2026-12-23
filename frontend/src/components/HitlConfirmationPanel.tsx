import { CheckCircle2, Layers, Loader2, ShieldAlert, XCircle } from "lucide-react";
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
  const leadingKeyword = response.sql.trim().split(/\s+/)[0]?.toUpperCase() ?? "";
  const isDdl = leadingKeyword === "CREATE" || leadingKeyword === "ALTER";
  const isHigh = response.risk_level === "high";

  const bannerClasses = isDdl
    ? "border-indigo-300 bg-indigo-50/75"
    : isHigh
      ? "border-rose-300 bg-rose-50/80"
      : "border-amber-300 bg-amber-50/80";
  const badgeClasses = isDdl
    ? "border-indigo-300 bg-indigo-100 text-indigo-900"
    : isHigh
      ? "border-rose-300 bg-rose-100 text-rose-800"
      : "border-amber-300 bg-amber-100 text-amber-800";

  return (
    <div className={`space-y-4 rounded-2xl border p-5 shadow-xs ${bannerClasses}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          {isDdl ? (
            <Layers className="mt-0.5 h-5 w-5 shrink-0 text-indigo-600" strokeWidth={1.75} />
          ) : (
            <ShieldAlert
              className={`mt-0.5 h-5 w-5 shrink-0 ${isHigh ? "text-rose-600" : "text-amber-600"}`}
              strokeWidth={1.75}
            />
          )}
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                {isDdl
                  ? "Schema DDL Change Approval Required (Dry-Run Rolled Back)"
                  : "Mutation Approval Required (Dry-Run Rolled Back)"}
              </h3>
              <span
                className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${badgeClasses}`}
              >
                {isDdl ? `DDL · ${leadingKeyword}` : `DML · ${leadingKeyword || "WRITE"}`}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-700">{response.message}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
          <span className={`rounded border px-2 py-0.5 font-semibold uppercase ${badgeClasses}`}>
            {response.risk_level || "medium"} · {response.risk_score ?? "-"}/100
          </span>
          {!isDdl && response.estimated_rows_affected !== undefined && (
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
        label={isDdl ? "Pending Schema DDL" : "Pending Mutation SQL"}
        confidence={response.confidence}
        confidenceLabel={response.confidence_label}
        confidenceTrace={response.confidence_trace}
      />

      <div className="flex flex-wrap items-center justify-end gap-2.5 pt-1">
        <button
          type="button"
          onClick={onCancel}
          disabled={isConfirming}
          className="btn-prisma-secondary inline-flex items-center gap-1.5 px-4 py-2 text-[13px]"
        >
          <XCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
          <span>Cancel</span>
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isConfirming}
          className="btn-prisma-primary inline-flex items-center gap-1.5 px-5 py-2 text-[13px]"
        >
          {isConfirming ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
              <span>{isDdl ? "Applying DDL..." : "Committing..."}</span>
            </>
          ) : (
            <>
              <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>{isDdl ? "Approve Schema Change" : "Approve & Commit"}</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
}
