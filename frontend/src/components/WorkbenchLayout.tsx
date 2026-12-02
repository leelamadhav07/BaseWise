import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Database,
  History,
  LogOut,
  Menu,
  TerminalSquare,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import { getDatabaseStatus } from "../api/database";
import { fetchSchema, refreshSchema } from "../api/schema";
import { useAuth } from "../context/AuthContext";
import type { SchemaResponse } from "../types/api";
import { BrandMark } from "./BrandMark";
import { ConnectDatabaseModal } from "./ConnectDatabaseModal";
import { SchemaExplorer } from "./SchemaExplorer";
import { SignatureFooter } from "./SignatureFooter";

export interface WorkbenchOutletContext {
  schema: SchemaResponse | null;
  isConnected: boolean;
  pendingInsert: { text: string; seq: number } | null;
  clearPendingInsert: () => void;
  openConnectModal: () => void;
  refreshWorkspaceSchema: () => Promise<void>;
}

export function WorkbenchLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [isConnected, setIsConnected] = useState(false);
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [schemaLoading, setSchemaLoading] = useState(true);
  const [schemaRefreshing, setSchemaRefreshing] = useState(false);
  const [schemaError, setSchemaError] = useState<string | null>(null);
  const [pendingInsert, setPendingInsert] = useState<{ text: string; seq: number } | null>(
    null,
  );

  const loadDatabaseAndSchema = useCallback(async () => {
    setSchemaLoading(true);
    setSchemaError(null);
    try {
      const status = await getDatabaseStatus();
      setIsConnected(status.connected);

      if (status.connected) {
        const loadedSchema = await fetchSchema();
        setSchema(loadedSchema);
      } else {
        // Attempt default connection introspection once; if server has default DATABASE_URL
        // configured in .env, GET /schema/ auto-connects cleanly.
        try {
          const loadedSchema = await fetchSchema();
          setSchema(loadedSchema);
          const nextStatus = await getDatabaseStatus();
          setIsConnected(nextStatus.connected);
        } catch {
          setSchema(null);
          setIsConnected(false);
        }
      }
    } catch (err) {
      setSchemaError(
        err instanceof ApiError ? err.message : "Unable to load database status.",
      );
    } finally {
      setSchemaLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDatabaseAndSchema();
  }, [loadDatabaseAndSchema]);

  const handleRefreshSchema = useCallback(async () => {
    setSchemaRefreshing(true);
    setSchemaError(null);
    try {
      const fresh = await refreshSchema();
      setSchema(fresh);
      const status = await getDatabaseStatus();
      setIsConnected(status.connected);
    } catch (err) {
      setSchemaError(
        err instanceof ApiError ? err.message : "Failed to refresh schema.",
      );
    } finally {
      setSchemaRefreshing(false);
    }
  }, []);

  const handleConnected = useCallback(async () => {
    setIsConnected(true);
    setSchemaError(null);
    setSchemaRefreshing(true);
    try {
      const fresh = await refreshSchema();
      setSchema(fresh);
    } catch (err) {
      setSchemaError(
        err instanceof ApiError ? err.message : "Connected, but failed to load schema.",
      );
    } finally {
      setSchemaRefreshing(false);
    }
  }, []);

  const handleDisconnected = useCallback(() => {
    setIsConnected(false);
    setSchema(null);
    setSchemaError(null);
  }, []);

  const handleInsertIdentifier = useCallback(
    (identifier: string) => {
      setPendingInsert({ text: identifier, seq: Date.now() });
      setMobileOpen(false);
      navigate("/");
    },
    [navigate],
  );

  const clearPendingInsert = useCallback(() => {
    setPendingInsert(null);
  }, []);

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#0F172A] text-slate-100">
      <div className="flex items-center justify-between border-b border-[#1E293B] px-4 py-3.5">
        <div className="flex items-center gap-2.5">
          <BrandMark className="h-7 w-7" />
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">BaseWise</div>
            <div className="text-[11px] text-slate-400">SQL Workbench</div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          aria-label="Close sidebar"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>

      {/* Navigation Switcher */}
      <nav className="space-y-1 border-b border-[#1E293B] p-3" aria-label="Workspace navigation">
        <NavLink
          to="/"
          end
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition ${
              isActive
                ? "bg-sky-500/15 text-sky-300 ring-1 ring-inset ring-sky-500/30"
                : "text-slate-300 hover:bg-slate-800/70 hover:text-white"
            }`
          }
        >
          <TerminalSquare className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          <span>Query Workspace</span>
        </NavLink>

        <NavLink
          to="/history"
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition ${
              isActive
                ? "bg-sky-500/15 text-sky-300 ring-1 ring-inset ring-sky-500/30"
                : "text-slate-300 hover:bg-slate-800/70 hover:text-white"
            }`
          }
        >
          <History className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          <span>Query History</span>
        </NavLink>
      </nav>

      {/* Connection Status Pill */}
      <div className="border-b border-[#1E293B] p-3">
        <button
          type="button"
          onClick={() => setConnectModalOpen(true)}
          className="flex w-full items-center justify-between rounded-md border border-[#1E293B] bg-[#111827] px-3 py-2 text-left transition hover:border-slate-700 hover:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]"
        >
          <span className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                isConnected ? "bg-emerald-400" : "bg-amber-400"
              }`}
            />
            <span className="text-xs font-medium text-slate-200">
              {isConnected ? "Postgres Connected" : "Not Connected"}
            </span>
          </span>
          <Database className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
        </button>
      </div>

      {/* Searchable Schema Explorer */}
      <SchemaExplorer
        schema={schema}
        isConnected={isConnected}
        isLoading={schemaLoading}
        isRefreshing={schemaRefreshing}
        error={schemaError}
        onRefresh={handleRefreshSchema}
        onInsertIdentifier={handleInsertIdentifier}
        onOpenConnectModal={() => setConnectModalOpen(true)}
      />

      {/* Authenticated User Footer */}
      <div className="border-t border-[#1E293B] bg-[#0B1120] p-3">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-xs font-semibold text-slate-100">
              {user?.full_name}
            </div>
            <div className="truncate text-[11px] text-slate-400">{user?.email}</div>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            title="Sign out"
            aria-label="Sign out"
            className="shrink-0 rounded-md border border-[#1E293B] bg-slate-900 p-2 text-slate-300 transition hover:border-slate-700 hover:bg-slate-800 hover:text-white focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]"
          >
            <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-slate-900">
      {/* Desktop Left Sidebar */}
      <aside className="hidden w-72 shrink-0 border-r border-[#1E293B] lg:sticky lg:top-0 lg:block lg:h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer Sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] border-r border-[#1E293B]">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile Top Bar */}
        <header className="flex items-center justify-between border-b border-[#E2E8F0] bg-white px-4 py-2.5 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="inline-flex items-center gap-2 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            aria-label="Open navigation and schema sidebar"
          >
            <Menu className="h-4 w-4" strokeWidth={1.75} />
            <span>Menu</span>
          </button>

          <div className="flex items-center gap-2">
            <BrandMark className="h-6 w-6" />
            <span className="text-sm font-semibold text-slate-900">BaseWise</span>
          </div>

          <button
            type="button"
            onClick={() => setConnectModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-xs font-medium text-slate-700"
          >
            <span
              className={`h-2 w-2 rounded-full ${
                isConnected ? "bg-emerald-500" : "bg-amber-400"
              }`}
            />
            <span>{isConnected ? "DB" : "Connect"}</span>
          </button>
        </header>

        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-6xl">
            <Outlet
              context={
                {
                  schema,
                  isConnected,
                  pendingInsert,
                  clearPendingInsert,
                  openConnectModal: () => setConnectModalOpen(true),
                  refreshWorkspaceSchema: handleRefreshSchema,
                } satisfies WorkbenchOutletContext
              }
            />
          </div>
        </main>

        <SignatureFooter />
      </div>

      <ConnectDatabaseModal
        isOpen={connectModalOpen}
        isConnected={isConnected}
        onClose={() => setConnectModalOpen(false)}
        onConnected={handleConnected}
        onDisconnected={handleDisconnected}
      />
    </div>
  );
}
