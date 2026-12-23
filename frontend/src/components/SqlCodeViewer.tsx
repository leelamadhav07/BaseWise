import { useMemo, useState } from "react";
import { Check, ChevronDown, Copy, Gauge, ShieldAlert, ShieldCheck } from "lucide-react";
import type { ConfidenceTrace } from "../types/api";

const SQL_KEYWORDS = new Set([
  "SELECT",
  "FROM",
  "WHERE",
  "INSERT",
  "INTO",
  "VALUES",
  "UPDATE",
  "SET",
  "DELETE",
  "RETURNING",
  "JOIN",
  "INNER",
  "LEFT",
  "RIGHT",
  "FULL",
  "OUTER",
  "ON",
  "AS",
  "AND",
  "OR",
  "NOT",
  "IN",
  "IS",
  "NULL",
  "TRUE",
  "FALSE",
  "ORDER",
  "BY",
  "GROUP",
  "HAVING",
  "LIMIT",
  "OFFSET",
  "ASC",
  "DESC",
  "DISTINCT",
  "UNION",
  "ALL",
  "WITH",
  "CASE",
  "WHEN",
  "THEN",
  "ELSE",
  "END",
  "COUNT",
  "SUM",
  "AVG",
  "MIN",
  "MAX",
  "COALESCE",
  "ROUND",
  "LIKE",
  "ILIKE",
  "BETWEEN",
  "EXISTS",
  "NOW",
  "INTERVAL",
]);

interface TokenPart {
  text: string;
  kind: "keyword" | "string" | "number" | "operator" | "plain";
}

function tokenizeLine(line: string): TokenPart[] {
  const regex =
    /('(?:''|[^'])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b|[(),.*;=<>!+\-*/]+|\s+)/g;
  const parts: TokenPart[] = [];
  let match: RegExpExecArray | null;
  let lastIndex = 0;

  while ((match = regex.exec(line)) !== null) {
    if (match.index > lastIndex) {
      parts.push({ text: line.slice(lastIndex, match.index), kind: "plain" });
    }
    const token = match[0];
    if (token.startsWith("'")) {
      parts.push({ text: token, kind: "string" });
    } else if (/^\d/.test(token)) {
      parts.push({ text: token, kind: "number" });
    } else if (/^[A-Za-z_]/.test(token) && SQL_KEYWORDS.has(token.toUpperCase())) {
      parts.push({ text: token, kind: "keyword" });
    } else if (/^[(),.*;=<>!+\-*/]+$/.test(token)) {
      parts.push({ text: token, kind: "operator" });
    } else {
      parts.push({ text: token, kind: "plain" });
    }
    lastIndex = regex.lastIndex;
  }

  if (lastIndex < line.length) {
    parts.push({ text: line.slice(lastIndex), kind: "plain" });
  }
  return parts;
}

function getRiskBadgeStyle(riskLevel?: string | null, safe?: boolean): string {
  if (safe === false || riskLevel === "blocked" || riskLevel === "high") {
    return "border-rose-500/30 bg-rose-500/10 text-rose-300";
  }
  if (riskLevel === "medium") {
    return "border-amber-500/30 bg-amber-500/10 text-amber-300";
  }
  return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
}

function getConfidencePillStyle(label?: string | null): string {
  if (label === "high") {
    return "border-[#00BBCB]/40 bg-[#00BBCB]/10 text-[#5EEAD4]";
  }
  if (label === "medium") {
    return "border-amber-500/30 bg-amber-500/10 text-amber-300";
  }
  return "border-rose-500/30 bg-rose-500/10 text-rose-300";
}

function formatTraceNumber(value?: number | null): string {
  return value === null || value === undefined ? "—" : value.toFixed(2);
}

function TraceItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2">
      <span className="shrink-0 text-slate-500">{label}</span>
      <span className="truncate text-slate-200" title={value}>
        {value}
      </span>
    </div>
  );
}

interface SqlCodeViewerProps {
  sql: string;
  safe?: boolean;
  riskScore?: number | null;
  riskLevel?: string | null;
  label?: string;
  confidence?: number | null;
  confidenceLabel?: string | null;
  confidenceTrace?: ConfidenceTrace | null;
}

export function SqlCodeViewer({
  sql,
  safe,
  riskScore,
  riskLevel,
  label = "Generated SQL",
  confidence,
  confidenceLabel,
  confidenceTrace,
}: SqlCodeViewerProps) {
  const [copied, setCopied] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const tokenizedLines = useMemo(
    () => sql.split("\n").map((line) => tokenizeLine(line)),
    [sql],
  );

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failure in restricted contexts
    }
  };

  return (
    <div className="overflow-hidden rounded-xl border border-[#2A2D37] bg-[#16181D]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 bg-[#1D2027] px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-[12px] font-medium tracking-wide text-slate-300">
            {label}
          </span>
          {(safe !== undefined || riskLevel) && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[12px] font-medium tabular-nums ${getRiskBadgeStyle(riskLevel, safe)}`}
            >
              {safe === false || riskLevel === "blocked" || riskLevel === "high" ? (
                <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} />
              )}
              <span>
                {safe === false ? "blocked" : riskLevel || "validated"}
                {riskScore !== undefined && riskScore !== null ? ` · ${riskScore}/100` : ""}
              </span>
            </span>
          )}
          {confidenceLabel && confidence !== undefined && confidence !== null && (
            <button
              type="button"
              onClick={() => setTraceOpen((open) => !open)}
              aria-expanded={traceOpen}
              disabled={!confidenceTrace}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[12px] font-medium tabular-nums transition disabled:cursor-default ${getConfidencePillStyle(confidenceLabel)}`}
            >
              <Gauge className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>
                {confidence.toFixed(2)} · {confidenceLabel}
              </span>
              {confidenceTrace && (
                <ChevronDown
                  className={`h-3 w-3 transition-transform ${traceOpen ? "rotate-180" : ""}`}
                  strokeWidth={2}
                />
              )}
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.06] px-3 py-1.5 text-[12px] font-medium text-slate-200 transition hover:bg-white/[0.12] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/40 active:scale-[0.98]"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-[#00BBCB]" strokeWidth={2} />
              <span className="text-[#00BBCB]">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
              <span>Copy SQL</span>
            </>
          )}
        </button>
      </div>

      {traceOpen && confidenceTrace && (
        <div className="border-b border-white/10 bg-[#1D2027] px-4 py-3">
          <div className="grid grid-cols-2 gap-x-6 gap-y-2 font-mono text-[12px] sm:grid-cols-3 lg:grid-cols-4">
            <TraceItem label="route" value={confidenceTrace.route || "—"} />
            <TraceItem
              label="selected_tables"
              value={confidenceTrace.selected_tables.join(", ") || "—"}
            />
            <TraceItem label="p1" value={formatTraceNumber(confidenceTrace.p1)} />
            <TraceItem
              label="p2"
              value={
                confidenceTrace.review_skipped
                  ? "skipped"
                  : formatTraceNumber(confidenceTrace.p2)
              }
            />
            <TraceItem label="e" value={formatTraceNumber(confidenceTrace.e)} />
            <TraceItem
              label="review_skipped"
              value={String(confidenceTrace.review_skipped)}
            />
            <TraceItem label="repairs_used" value={String(confidenceTrace.repairs_used)} />
          </div>
          {confidenceTrace.veto_reasons.length > 0 && (
            <ul className="mt-2.5 list-disc space-y-1 pl-5 font-mono text-[12px] text-amber-300/90">
              {confidenceTrace.veto_reasons.map((reason, index) => (
                <li key={index}>{reason}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="overflow-x-auto p-4 font-mono text-[13px] leading-6 text-slate-100">
        <table className="w-full border-collapse">
          <tbody>
            {tokenizedLines.map((lineTokens, lineIdx) => (
              <tr key={lineIdx}>
                <td className="w-8 pr-4 text-right text-[12px] text-slate-600 select-none tabular-nums">
                  {lineIdx + 1}
                </td>
                <td className="whitespace-pre">
                  {lineTokens.length === 0 ? (
                    <span>&nbsp;</span>
                  ) : (
                    lineTokens.map((part, idx) => {
                      if (part.kind === "keyword") {
                        return (
                          <span key={idx} className="font-semibold text-[#5EEAD4]">
                            {part.text}
                          </span>
                        );
                      }
                      if (part.kind === "string") {
                        return (
                          <span key={idx} className="text-emerald-300">
                            {part.text}
                          </span>
                        );
                      }
                      if (part.kind === "number") {
                        return (
                          <span key={idx} className="text-amber-300">
                            {part.text}
                          </span>
                        );
                      }
                      if (part.kind === "operator") {
                        return (
                          <span key={idx} className="text-slate-400">
                            {part.text}
                          </span>
                        );
                      }
                      return <span key={idx}>{part.text}</span>;
                    })
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
