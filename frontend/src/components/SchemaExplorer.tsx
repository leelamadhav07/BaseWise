import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Database,
  KeyRound,
  Link2,
  Loader2,
  RefreshCw,
  Search,
  Table2,
} from "lucide-react";
import type { SchemaResponse } from "../types/api";

interface SchemaExplorerProps {
  schema: SchemaResponse | null;
  isConnected: boolean;
  isLoading: boolean;
  isRefreshing: boolean;
  error: string | null;
  onRefresh: () => void;
  onInsertIdentifier: (identifier: string) => void;
  onOpenConnectModal: () => void;
}

export function SchemaExplorer({
  schema,
  isConnected,
  isLoading,
  isRefreshing,
  error,
  onRefresh,
  onInsertIdentifier,
  onOpenConnectModal,
}: SchemaExplorerProps) {
  const [searchTerm, setSearchTerm] = useState("");
  const [expandedTables, setExpandedTables] = useState<Record<string, boolean>>({});

  const tableEntries = useMemo(() => {
    if (!schema?.tables) return [];
    const term = searchTerm.trim().toLowerCase();
    const entries = Object.entries(schema.tables).sort(([a], [b]) => a.localeCompare(b));
    if (!term) return entries;

    return entries.filter(([tableName, info]) => {
      if (tableName.toLowerCase().includes(term)) return true;
      return info.columns.some((col) => col.name.toLowerCase().includes(term));
    });
  }, [schema, searchTerm]);

  const toggleTable = (tableName: string) => {
    setExpandedTables((prev) => ({ ...prev, [tableName]: !prev[tableName] }));
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between px-3 py-2">
        <span className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
          Schema Explorer
        </span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={isLoading || isRefreshing}
          title="Refresh schema cache"
          aria-label="Refresh schema"
          className="rounded p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-40"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-sky-400" : ""}`}
            strokeWidth={1.75}
          />
        </button>
      </div>

      <div className="px-3 pb-2">
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-500"
            strokeWidth={1.75}
          />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter tables or columns..."
            className="w-full rounded-md border border-[#1E293B] bg-slate-900/90 py-1.5 pr-2.5 pl-8 text-xs text-slate-200 placeholder:text-slate-500 focus:border-[#0EA5E9] focus:outline-none"
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {isLoading ? (
          <div className="flex items-center gap-2 px-2 py-4 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400" strokeWidth={1.75} />
            <span>Introspecting tables...</span>
          </div>
        ) : !isConnected && !schema ? (
          <div className="mx-1 rounded-md border border-[#1E293B] bg-slate-900/60 p-3 text-xs text-slate-400">
            <div className="flex items-center gap-2 font-medium text-slate-300">
              <Database className="h-3.5 w-3.5 text-slate-500" strokeWidth={1.75} />
              <span>No active database</span>
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
              {error || "Connect a PostgreSQL or Supabase database to browse tables and columns."}
            </p>
            <button
              type="button"
              onClick={onOpenConnectModal}
              className="mt-2.5 w-full rounded border border-sky-500/40 bg-sky-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-sky-300 transition hover:bg-sky-500/20"
            >
              Connect Database
            </button>
          </div>
        ) : error ? (
          <div className="mx-1 rounded-md border border-rose-500/30 bg-rose-500/10 p-2.5 text-[11px] text-rose-300">
            {error}
          </div>
        ) : tableEntries.length === 0 ? (
          <div className="px-2 py-4 text-xs text-slate-500">
            {searchTerm ? "No matching tables or columns." : "No public tables discovered."}
          </div>
        ) : (
          <ul className="space-y-0.5">
            {tableEntries.map(([tableName, info]) => {
              const isExpanded = Boolean(expandedTables[tableName] || searchTerm.trim());
              const pkSet = new Set(info.primary_keys || []);
              const fkMap = new Map(
                (info.foreign_keys || []).map((fk) => [fk.column, fk]),
              );

              return (
                <li key={tableName}>
                  <div className="group flex items-center rounded-md hover:bg-slate-800/70">
                    <button
                      type="button"
                      onClick={() => toggleTable(tableName)}
                      className="flex items-center py-1.5 pl-1.5 pr-1 text-slate-400 hover:text-slate-200"
                      aria-label={isExpanded ? `Collapse ${tableName}` : `Expand ${tableName}`}
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={() => onInsertIdentifier(tableName)}
                      title={`Insert "${tableName}" into prompt`}
                      className="flex min-w-0 flex-1 items-center justify-between py-1.5 pr-2 text-left"
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <Table2 className="h-3.5 w-3.5 shrink-0 text-sky-400" strokeWidth={1.75} />
                        <span className="truncate font-mono text-xs font-medium text-slate-200 group-hover:text-white">
                          {tableName}
                        </span>
                      </span>
                      <span className="ml-2 shrink-0 font-mono text-[10px] text-slate-500 tabular-nums">
                        {info.columns.length}
                      </span>
                    </button>
                  </div>

                  {isExpanded && (
                    <ul className="ml-4 space-y-0.5 border-l border-[#1E293B] pl-2.5 py-0.5">
                      {info.columns.map((col) => {
                        const isPk = pkSet.has(col.name);
                        const fk = fkMap.get(col.name);
                        return (
                          <li key={col.name}>
                            <button
                              type="button"
                              onClick={() => onInsertIdentifier(`${tableName}.${col.name}`)}
                              title={`Insert "${tableName}.${col.name}" into prompt`}
                              className="flex w-full items-center justify-between gap-2 rounded px-1.5 py-1 text-left transition hover:bg-slate-800/60"
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                {isPk ? (
                                  <KeyRound
                                    className="h-3 w-3 shrink-0 text-amber-400"
                                    strokeWidth={1.75}
                                    aria-label="Primary key"
                                  />
                                ) : fk ? (
                                  <Link2
                                    className="h-3 w-3 shrink-0 text-sky-400"
                                    strokeWidth={1.75}
                                    aria-label={`Foreign key to ${fk.references_table}.${fk.references_column}`}
                                  />
                                ) : (
                                  <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-slate-600" />
                                )}
                                <span className="truncate font-mono text-[11px] text-slate-300">
                                  {col.name}
                                </span>
                              </span>

                              <span className="flex shrink-0 items-center gap-1">
                                {isPk && (
                                  <span className="rounded bg-amber-500/15 px-1 font-mono text-[9px] font-semibold text-amber-300">
                                    PK
                                  </span>
                                )}
                                {fk && (
                                  <span
                                    title={`References ${fk.references_table}.${fk.references_column}`}
                                    className="rounded bg-sky-500/15 px-1 font-mono text-[9px] font-semibold text-sky-300"
                                  >
                                    FK
                                  </span>
                                )}
                                <span className="font-mono text-[10px] text-slate-500">
                                  {col.type}
                                </span>
                              </span>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
