import { useEffect, useMemo, useState } from "react";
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
  const [flashedIdentifier, setFlashedIdentifier] = useState<string | null>(null);

  useEffect(() => {
    if (!flashedIdentifier) return;
    const timer = window.setTimeout(() => setFlashedIdentifier(null), 450);
    return () => window.clearTimeout(timer);
  }, [flashedIdentifier]);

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

  const handleSelectIdentifier = (identifier: string) => {
    setFlashedIdentifier(identifier);
    onInsertIdentifier(identifier);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-[#FFFBF7]">
      <div className="flex items-center justify-between border-b border-[#E5E5E5] px-4 py-3">
        <div>
          <span className="font-mono text-[11px] font-medium tracking-wider text-[#646567] uppercase">
            Schema Inspector
          </span>
          {isConnected && schema && (
            <span className="ml-2 rounded border border-[#E5E5E5] bg-white px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#151515] tabular-nums">
              {Object.keys(schema.tables).length}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={!isConnected || isLoading || isRefreshing}
          title={isConnected ? "Refresh schema cache" : "Connect a database first"}
          aria-label="Refresh schema"
          className="btn-prisma-secondary inline-flex h-7 w-7 items-center justify-center"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-[#00BBCB]" : ""}`}
            strokeWidth={1.75}
          />
        </button>
      </div>

      <div className="border-b border-[#E5E5E5] p-3">
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[#646567]"
            strokeWidth={1.75}
          />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter tables or columns..."
            className="h-9 w-full rounded-lg border border-[#DBDBDB] bg-white pr-3 pl-8.5 text-[13px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#00BBCB] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/25"
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto bg-[#FFFBF7] p-2.5">
        {isLoading ? (
          <div className="flex items-center gap-2 px-2.5 py-4 text-[13px] text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" strokeWidth={1.75} />
            <span>Introspecting tables...</span>
          </div>
        ) : !isConnected && !schema ? (
          <div className="rounded-xl border border-[#E5E5E5] bg-gradient-to-br from-[#FFF5EB] via-[#FDF9F3] to-white p-3.5 text-[13px] text-[#3A3B3C]">
            <div className="flex items-center gap-2 font-display text-[14px] font-medium text-[#151515]">
              <Database className="h-4 w-4 text-[#F59E0B]" strokeWidth={1.75} />
              <span>No active database</span>
            </div>
            <p className="mt-1.5 text-[12px] leading-relaxed text-[#646567]">
              {error || "Connect a PostgreSQL or Supabase database to browse tables and columns."}
            </p>
            <button
              type="button"
              onClick={onOpenConnectModal}
              className="btn-prisma-primary mt-3 w-full rounded-full px-3 py-1.5 text-[12px] shadow-[0_6px_18px_-6px_rgba(245,158,11,0.3)]"
            >
              Connect Database
            </button>
          </div>
        ) : error ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-[12px] text-rose-700">
            {error}
          </div>
        ) : tableEntries.length === 0 ? (
          <div className="px-2.5 py-4 text-[13px] text-slate-500">
            {searchTerm ? "No matching tables or columns." : "No public tables discovered."}
          </div>
        ) : (
          <ul className="space-y-1">
            {tableEntries.map(([tableName, info]) => {
              const isExpanded = Boolean(expandedTables[tableName] || searchTerm.trim());
              const pkSet = new Set(info.primary_keys || []);
              const fkMap = new Map(
                (info.foreign_keys || []).map((fk) => [fk.column, fk]),
              );
              const tableFlashed = flashedIdentifier === tableName;

              return (
                <li key={tableName}>
                  <div
                    className={`group flex items-center rounded-lg transition-colors ${
                      tableFlashed
                        ? "bg-[#F4F7F7] ring-1 ring-[#00BBCB]/50"
                        : "hover:bg-white"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => toggleTable(tableName)}
                      className="flex items-center py-1.5 pr-1 pl-1.5 text-[#646567] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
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
                      onClick={() => handleSelectIdentifier(tableName)}
                      title={`Insert "${tableName}" into prompt`}
                      className="flex min-w-0 flex-1 items-center justify-between py-1.5 pr-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <Table2
                          className="h-3.5 w-3.5 shrink-0 text-[#F59E0B]"
                          strokeWidth={1.75}
                        />
                        <span className="truncate font-mono text-[12px] font-medium text-[#151515]">
                          {tableName}
                        </span>
                      </span>
                      <span className="ml-2 shrink-0 rounded border border-[#F0F0F0] bg-[#F5F5F5] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#646567] tabular-nums">
                        {info.columns.length}
                      </span>
                    </button>
                  </div>

                  {isExpanded && (
                    <ul className="mt-0.5 ml-3.5 space-y-0.5 border-l border-slate-200 pl-2.5 py-0.5">
                      {info.columns.map((col) => {
                        const isPk = pkSet.has(col.name);
                        const fk = fkMap.get(col.name);
                        const fullId = `${tableName}.${col.name}`;
                        const colFlashed = flashedIdentifier === fullId;

                        return (
                          <li key={col.name}>
                            <button
                              type="button"
                              onClick={() => handleSelectIdentifier(fullId)}
                              title={`Insert "${fullId}" into prompt`}
                              className={`flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 ${
                                colFlashed
                                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                                  : "hover:bg-white"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                {isPk ? (
                                  <KeyRound
                                    className="h-3 w-3 shrink-0 text-amber-500"
                                    strokeWidth={1.75}
                                    aria-label="Primary key"
                                  />
                                ) : fk ? (
                                  <Link2
                                    className="h-3 w-3 shrink-0 text-indigo-500"
                                    strokeWidth={1.75}
                                    aria-label={`Foreign key to ${fk.references_table}.${fk.references_column}`}
                                  />
                                ) : (
                                  <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-slate-300" />
                                )}
                                <span
                                  className={`truncate font-mono text-[12px] ${
                                    colFlashed ? "font-semibold text-indigo-700" : "text-slate-700"
                                  }`}
                                >
                                  {col.name}
                                </span>
                              </span>

                              <span className="flex shrink-0 items-center gap-1">
                                {isPk && (
                                  <span className="rounded bg-amber-100 px-1 font-mono text-[10px] font-semibold text-amber-800">
                                    PK
                                  </span>
                                )}
                                {fk && (
                                  <span
                                    title={`References ${fk.references_table}.${fk.references_column}`}
                                    className="rounded bg-indigo-50 px-1 font-mono text-[10px] font-semibold text-indigo-700"
                                  >
                                    FK
                                  </span>
                                )}
                                <span className="font-mono text-[10px] text-slate-400">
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
