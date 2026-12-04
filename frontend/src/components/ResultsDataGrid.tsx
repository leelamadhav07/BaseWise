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
  const singleColumn = columns.length === 1;
  const compactTable = columns.length <= 2;

  // Determine uniform alignment per column so headers and cells always stack identically.
  const numericColumns = columns.map((_, colIdx) => {
    if (singleColumn) return false;
    let sawValue = false;
    for (const row of rows) {
      const cell = row[colIdx];
      if (cell === null || cell === undefined) continue;
      sawValue = true;
      if (!isNumericValue(cell)) return false;
    }
    return sawValue;
  });

  return (
    <div className="surface-card overflow-hidden rounded-2xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 bg-[#F8FAFC] px-4 py-3">
        <div className="flex items-center gap-2">
          <Table2 className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
          <h3 className="text-[12px] font-semibold tracking-wider text-slate-600 uppercase">
            {title}
          </h3>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[12px] text-slate-600 tabular-nums">
          <span className="rounded-md border border-slate-200 bg-white px-2.5 py-0.5 font-mono font-medium">
            {row_count} {row_count === 1 ? "row" : "rows"}
          </span>
          {rows_affected !== undefined && rows_affected !== null && (
            <span className="rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 font-mono font-medium text-indigo-700">
              {rows_affected} affected
            </span>
          )}
          {execution_time_ms !== undefined && execution_time_ms !== null && (
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-0.5 font-mono">
              <Clock className="h-3 w-3 text-slate-400" strokeWidth={1.75} />
              {execution_time_ms.toFixed(1)} ms
            </span>
          )}
        </div>
      </div>

      {truncated && (
        <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-[13px] text-amber-800">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" strokeWidth={1.75} />
          <span>
            Results truncated to the maximum preview limit ({row_count} rows shown). Refine your
            filter for narrower results.
          </span>
        </div>
      )}

      {columns.length === 0 || rows.length === 0 ? (
        <div className="px-5 py-10 text-center text-[15px] text-slate-600">
          {rows_affected !== undefined && rows_affected !== null
            ? `Statement completed (${rows_affected} row${rows_affected === 1 ? "" : "s"} affected; no RETURNING columns).`
            : "Query executed successfully with 0 matching rows."}
        </div>
      ) : (
        <div className="max-h-[460px] overflow-auto">
          <table
            className={`${compactTable ? "min-w-[280px]" : "min-w-full"} border-collapse text-left text-[13px]`}
          >
            <thead className="sticky top-0 z-10 bg-[#F8FAFC]/95 backdrop-blur-xs">
              <tr className="border-b border-slate-200">
                <th className="w-12 border-r border-slate-200 px-3 py-2.5 text-right font-mono text-[12px] font-medium text-slate-400">
                  #
                </th>
                {columns.map((col, idx) => (
                  <th
                    key={`${col}-${idx}`}
                    className={`whitespace-nowrap border-r border-slate-200 px-4 py-2.5 font-mono text-[12px] font-semibold text-slate-700 last:border-r-0 ${
                      numericColumns[idx] ? "text-right" : "text-left"
                    }`}
                  >
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200/80">
              {rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="transition-colors hover:bg-[#F8FAFC]">
                  <td className="border-r border-slate-200 bg-[#F8FAFC]/60 px-3 py-2.5 text-right font-mono text-[12px] text-slate-400 tabular-nums">
                    {rowIdx + 1}
                  </td>
                  {columns.map((_, colIdx) => {
                    const cell = row[colIdx];
                    const numericCol = numericColumns[colIdx];
                    const numericCell = isNumericValue(cell);
                    return (
                      <td
                        key={colIdx}
                        className={`max-w-[340px] truncate border-r border-slate-200 px-4 py-2.5 font-mono text-[13px] last:border-r-0 ${
                          numericCol ? "text-right" : "text-left"
                        } ${numericCell ? "text-[#0F172A] tabular-nums" : "text-slate-700"}`}
                        title={cell === null || cell === undefined ? "NULL" : formatCellValue(cell)}
                      >
                        {cell === null || cell === undefined ? (
                          <span className="inline-block rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium tracking-wider text-slate-500 uppercase">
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
