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
  const sqlText = response.sql ?? "";
  const leadingKeyword = sqlText.trim().split(/\s+/)[0]?.toUpperCase() ?? "";
  const isDdl = leadingKeyword === "CREATE" || leadingKeyword === "ALTER";
  const isHigh = response.risk_level === "high";
  const isScopeError =
    response.message.toLowerCase().includes("database:write") ||
    response.message.toLowerCase().includes("read & write");

  const bannerClasses = isDdl
    ? "border-indigo-200 bg-indigo-50/60"
    : isHigh
      ? "border-rose-200 bg-rose-50/70"
      : "border-amber-200 bg-amber-50/70";
  const badgeClasses = isDdl
    ? "border-indigo-200 bg-indigo-100 text-indigo-900"
    : isHigh
      ? "border-rose-200 bg-rose-100 text-rose-800"
      : "border-amber-200 bg-amber-100 text-amber-800";

  return (
    <div className={`space-y-4 rounded-lg border p-5 ${bannerClasses}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          {isDdl ? (
            <Layers className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" strokeWidth={1.75} />
          ) : (
            <ShieldAlert
              className={`mt-0.5 h-4 w-4 shrink-0 ${isHigh ? "text-rose-600" : "text-amber-600"}`}
              strokeWidth={1.75}
            />
          )}
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[14px] font-medium text-[#111111]">
                {isDdl
                  ? "Confirm schema change"
                  : "Confirm database mutation"}
              </h3>
              <span
                className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase ${badgeClasses}`}
              >
                {isDdl ? `DDL · ${leadingKeyword}` : `DML · ${leadingKeyword || "WRITE"}`}
              </span>
            </div>
            <p className="mt-1 text-[13px] text-[#3A3B3C]">{response.message}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
          <span className={`rounded border px-2 py-0.5 font-medium uppercase ${badgeClasses}`}>
            {response.risk_level || "medium"} · {response.risk_score ?? "-"}/100
          </span>
          {!isDdl && response.estimated_rows_affected != null && (
            <span className="rounded border border-[#E5E5E5] bg-white px-2 py-0.5 text-[#111111]">
              Est. {response.estimated_rows_affected} row(s)
            </span>
          )}
        </div>
      </div>

      {isScopeError && (
        <div className="rounded-md border border-amber-300 bg-white px-3.5 py-2.5 text-[12px] text-amber-900">
          Open <strong>Supabase Organization Settings → OAuth Apps</strong>, enable{" "}
          <strong>Database: Read &amp; Write</strong>, then disconnect and reconnect Supabase in the
          connection modal before clicking <strong>Confirm &amp; Execute</strong>.
        </div>
      )}

      {response.risk_reasons && response.risk_reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-[12px] text-[#555555]">
          {response.risk_reasons.map((reason, idx) => (
            <li key={idx}>{reason}</li>
          ))}
        </ul>
      )}

      {sqlText && (
        <SqlCodeViewer
          sql={sqlText}
          safe={response.safe}
          riskScore={response.risk_score}
          riskLevel={response.risk_level}
          label={isDdl ? "Pending Schema DDL" : "Pending Mutation SQL"}
          confidence={response.confidence}
          confidenceLabel={response.confidence_label}
          confidenceTrace={response.confidence_trace}
        />
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <button
          type="button"
          onClick={onCancel}
          disabled={isConfirming}
          className="btn-prisma-secondary inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px]"
        >
          <XCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
          <span>Cancel</span>
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isConfirming}
          className="btn-prisma-primary inline-flex items-center gap-1.5 rounded-md px-4 py-1.5 text-[13px]"
        >
          {isConfirming ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
              <span>Executing…</span>
            </>
          ) : (
            <>
              <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Confirm &amp; Execute</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
}
