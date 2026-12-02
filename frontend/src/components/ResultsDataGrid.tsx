import { AlertTriangle, Clock, Table2 } from "lucide-react";
import type { QueryExecutionResult } from "../types/api";

interface ResultsDataGridProps {
  result: QueryExecutionResult;
  title?: string;
}

function isNumericValue(value: unknown): boolean {
  return typeof value === "number" && Number.isFinite(value);
}

function formatCellValue(value: unknown): string {
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}

export function ResultsDataGrid({ result, title = "Query Results" }: ResultsDataGridProps) {
  const { columns, rows, row_count, truncated, execution_time_ms, rows_affected } = result;

  return (
    <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-slate-50/70 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Table2 className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
          <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
            {title}
          </h3>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 tabular-nums">
          <span className="rounded border border-[#E2E8F0] bg-white px-2 py-0.5 font-mono font-medium">
            {row_count} {row_count === 1 ? "row" : "rows"}
          </span>
          {rows_affected !== undefined && rows_affected !== null && (
            <span className="rounded border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono font-medium text-sky-800">
              {rows_affected} affected
            </span>
          )}
          {execution_time_ms !== undefined && execution_time_ms !== null && (
            <span className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2 py-0.5 font-mono">
              <Clock className="h-3 w-3 text-slate-400" strokeWidth={1.75} />
              {execution_time_ms.toFixed(1)} ms
            </span>
          )}
        </div>
      </div>

      {truncated && (
        <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" strokeWidth={1.75} />
          <span>
            Results truncated to the maximum preview limit ({row_count} rows shown). Refine your
            filter for narrower results.
          </span>
        </div>
      )}

      {columns.length === 0 || rows.length === 0 ? (
        <div className="px-4 py-8 text-center text-sm text-slate-500">
          {rows_affected !== undefined && rows_affected !== null
            ? `Statement completed (${rows_affected} row${rows_affected === 1 ? "" : "s"} affected; no RETURNING columns).`
            : "Query executed successfully with 0 matching rows."}
        </div>
      ) : (
        <div className="max-h-[440px] overflow-auto">
          <table className="min-w-full border-collapse text-left text-sm">
            <thead className="sticky top-0 z-10 bg-slate-100/95 backdrop-blur-xs">
              <tr className="border-b border-[#E2E8F0]">
                <th className="w-12 border-r border-[#E2E8F0] px-3 py-2 text-right font-mono text-[11px] font-medium text-slate-400">
                  #
                </th>
                {columns.map((col, idx) => (
                  <th
                    key={`${col}-${idx}`}
                    className="whitespace-nowrap border-r border-[#E2E8F0] px-3.5 py-2 font-mono text-xs font-semibold text-slate-700 last:border-r-0"
                  >
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="transition-colors hover:bg-slate-50/90">
                  <td className="border-r border-[#E2E8F0] bg-slate-50/40 px-3 py-2 text-right font-mono text-[11px] text-slate-400 tabular-nums">
                    {rowIdx + 1}
                  </td>
                  {columns.map((_, colIdx) => {
                    const cell = row[colIdx];
                    const numeric = isNumericValue(cell);
                    return (
                      <td
                        key={colIdx}
                        className={`max-w-[340px] truncate border-r border-[#E2E8F0] px-3.5 py-2 font-mono text-xs last:border-r-0 ${
                          numeric ? "text-right text-slate-800 tabular-nums" : "text-slate-700"
                        }`}
                        title={cell === null || cell === undefined ? "NULL" : formatCellValue(cell)}
                      >
                        {cell === null || cell === undefined ? (
                          <span className="inline-block rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium tracking-wider text-slate-500 uppercase">
                            NULL
                          </span>
                        ) : (
                          formatCellValue(cell)
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
