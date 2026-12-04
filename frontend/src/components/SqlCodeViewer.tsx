import { useMemo, useState } from "react";
import { Check, Copy, ShieldAlert, ShieldCheck } from "lucide-react";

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

interface SqlCodeViewerProps {
  sql: string;
  safe?: boolean;
  riskScore?: number | null;
  riskLevel?: string | null;
  label?: string;
}

export function SqlCodeViewer({
  sql,
  safe,
  riskScore,
  riskLevel,
  label = "Generated SQL",
}: SqlCodeViewerProps) {
  const [copied, setCopied] = useState(false);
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
    <div className="overflow-hidden rounded-2xl border border-slate-800 bg-[#0D1117] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 bg-[#161B22] px-4 py-2.5">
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
        </div>

        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-[12px] font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400/50 active:scale-[0.98]"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-emerald-400" strokeWidth={2} />
              <span className="text-emerald-300">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
              <span>Copy SQL</span>
            </>
          )}
        </button>
      </div>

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
                          <span key={idx} className="font-semibold text-indigo-300">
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
