import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  ChevronDown,
  Database,
  History,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  TerminalSquare,
  Unplug,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import { disconnectDatabase, getDatabaseStatus } from "../api/database";
import { fetchSchema, refreshSchema } from "../api/schema";
import { useAuth } from "../context/AuthContext";
import type { SchemaResponse } from "../types/api";
import { BrandMark } from "./BrandMark";
import { ConnectDatabaseModal } from "./ConnectDatabaseModal";
import { SchemaExplorer } from "./SchemaExplorer";

export interface WorkbenchOutletContext {
  schema: SchemaResponse | null;
  isConnected: boolean;
  pendingInsert: { text: string; seq: number } | null;
  clearPendingInsert: () => void;
  openConnectModal: () => void;
  refreshWorkspaceSchema: () => Promise<void>;
}

function getUserInitials(fullName?: string, email?: string): string {
  const source = (fullName || email || "BW").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export function WorkbenchLayout() {
  const { user } = useAuth();
  return <WorkbenchShell key={user?.id ?? "anon"} />;
}

function WorkbenchShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const userMenuRef = useRef<HTMLDivElement | null>(null);

  const [mobileOpen, setMobileOpen] = useState(false);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [isConnected, setIsConnected] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string>("Not connected");
  const [disconnecting, setDisconnecting] = useState(false);
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [schemaLoading, setSchemaLoading] = useState(true);
  const [schemaRefreshing, setSchemaRefreshing] = useState(false);
  const [schemaError, setSchemaError] = useState<string | null>(null);
  const [pendingInsert, setPendingInsert] = useState<{ text: string; seq: number } | null>(
    null,
  );

  const isWorkspaceRoute = location.pathname === "/workspace";

  useEffect(() => {
    if (!userMenuOpen) return;
    const handleOutside = (event: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setUserMenuOpen(false);
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [userMenuOpen]);

  const loadDatabaseAndSchema = useCallback(async () => {
    setSchemaLoading(true);
    setSchemaError(null);
    try {
      const status = await getDatabaseStatus();
      setIsConnected(status.connected);
      setStatusMessage(status.message || (status.connected ? "Connected" : "Not connected"));

      if (status.connected) {
        const loadedSchema = await fetchSchema();
        setSchema(loadedSchema);
      } else {
        setSchema(null);
      }
    } catch (err) {
      setIsConnected(false);
      setStatusMessage("Not connected");
      setSchema(null);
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
      setStatusMessage(status.message || (status.connected ? "Connected" : "Not connected"));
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
    setStatusMessage("Postgres Connected");
    setSchemaError(null);
    setSchemaRefreshing(true);
    try {
      const fresh = await refreshSchema();
      setSchema(fresh);
      const status = await getDatabaseStatus();
      setStatusMessage(status.message || "Postgres Connected");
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
    setStatusMessage("Not connected");
    setSchema(null);
    setSchemaError(null);
    setPendingInsert(null);
  }, []);

  const handleQuickDisconnect = useCallback(async () => {
    if (disconnecting) return;
    setDisconnecting(true);
    try {
      await disconnectDatabase();
      handleDisconnected();
    } catch (err) {
      setSchemaError(
        err instanceof ApiError ? err.message : "Failed to disconnect database.",
      );
    } finally {
      setDisconnecting(false);
    }
  }, [disconnecting, handleDisconnected]);

  const handleLogout = useCallback(async () => {
    setUserMenuOpen(false);
    setIsConnected(false);
    setStatusMessage("Not connected");
    setSchema(null);
    setSchemaError(null);
    setPendingInsert(null);
    await logout();
  }, [logout]);

  const handleInsertIdentifier = useCallback(
    (identifier: string) => {
      setPendingInsert({ text: identifier, seq: Date.now() });
      setMobileOpen(false);
      navigate("/workspace");
    },
    [navigate],
  );

  const clearPendingInsert = useCallback(() => {
    setPendingInsert(null);
  }, []);

  const initials = getUserInitials(user?.full_name, user?.email);

  return (
    <div className="flex min-h-screen flex-col bg-[#F6F7F9] text-[#0F172A]">
      {/* Frosted Top Studio Navigation Bar */}
      <header className="sticky top-0 z-40 h-16 border-b border-slate-200/80 bg-white/85 backdrop-blur-xl">
        <div className="flex h-full items-center justify-between gap-3 px-4 sm:px-6">
          {/* Left: Inspector Toggle + Brand + Segmented Pill Switcher */}
          <div className="flex min-w-0 items-center gap-3">
            {isWorkspaceRoute && (
              <>
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  className="btn-secondary inline-flex h-9 w-9 items-center justify-center rounded-lg lg:hidden"
                  aria-label="Open schema inspector"
                >
                  <Menu className="h-4 w-4" strokeWidth={1.75} />
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorCollapsed((prev) => !prev)}
                  className="btn-secondary hidden h-9 w-9 items-center justify-center rounded-lg lg:inline-flex"
                  aria-label={inspectorCollapsed ? "Show schema inspector" : "Hide schema inspector"}
                  title={inspectorCollapsed ? "Show schema inspector" : "Hide schema inspector"}
                >
                  {inspectorCollapsed ? (
                    <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} />
                  ) : (
                    <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} />
                  )}
                </button>
              </>
            )}

            <Link
              to="/"
              className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30"
            >
              <BrandMark className="h-7 w-7" />
              <span className="hidden text-[16px] font-semibold tracking-[-0.02em] text-[#0F172A] sm:inline">
                BaseWise
              </span>
            </Link>

            {/* Segmented Pill Switcher */}
            <nav
              aria-label="Studio navigation"
              className="ml-1 flex items-center gap-1 rounded-full border border-slate-200/90 bg-[#F8FAFC] p-1"
            >
              <NavLink
                to="/workspace"
                end
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 ${
                    isActive
                      ? "bg-indigo-600 text-white shadow-xs"
                      : "text-slate-600 hover:text-[#0F172A]"
                  }`
                }
              >
                <TerminalSquare className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Workbench</span>
              </NavLink>

              <NavLink
                to="/history"
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 ${
                    isActive
                      ? "bg-indigo-600 text-white shadow-xs"
                      : "text-slate-600 hover:text-[#0F172A]"
                  }`
                }
              >
                <History className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span className="hidden sm:inline">Query History</span>
                <span className="sm:hidden">History</span>
              </NavLink>

              <Link
                to="/"
                className="hidden rounded-full px-3.5 py-1.5 text-[13px] font-medium text-slate-500 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 md:inline-flex"
              >
                Overview
              </Link>
            </nav>
          </div>

          {/* Right: Live DB Connection Pill + Connect/Manage + User Menu */}
          <div className="flex items-center gap-2.5">
            <div
              title={statusMessage}
              className={`hidden items-center gap-2 rounded-full border px-3 py-1.5 text-[12px] font-medium sm:inline-flex ${
                isConnected
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-slate-200 bg-[#F8FAFC] text-slate-600"
              }`}
            >
              <span className="relative flex h-2 w-2">
                {isConnected && (
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-70" />
                )}
                <span
                  className={`relative inline-flex h-2 w-2 rounded-full ${
                    isConnected ? "bg-emerald-500" : "bg-amber-400"
                  }`}
                />
              </span>
              <span>{isConnected ? "PostgreSQL Connected" : "Not Connected"}</span>
            </div>

            <button
              type="button"
              onClick={() => setConnectModalOpen(true)}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-medium ${
                isConnected ? "btn-secondary" : "btn-obsidian"
              }`}
            >
              <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span className="hidden md:inline">
                {isConnected ? "Manage DB" : "Connect DB"}
              </span>
            </button>

            {isConnected && (
              <button
                type="button"
                onClick={() => void handleQuickDisconnect()}
                disabled={disconnecting}
                title="Disconnect database"
                aria-label="Disconnect database"
                className="btn-secondary hidden h-9 w-9 items-center justify-center rounded-full text-rose-600 hover:border-rose-200 hover:bg-rose-50 sm:inline-flex"
              >
                <Unplug className="h-3.5 w-3.5" strokeWidth={1.75} />
              </button>
            )}

            {/* User Avatar Menu */}
            <div ref={userMenuRef} className="relative">
              <button
                type="button"
                onClick={() => setUserMenuOpen((prev) => !prev)}
                aria-expanded={userMenuOpen}
                aria-haspopup="menu"
                className="btn-secondary inline-flex items-center gap-2 rounded-full py-1 pr-2.5 pl-1"
              >
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#0F172A] text-[11px] font-semibold text-white">
                  {initials}
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 text-slate-500 transition-transform ${
                    userMenuOpen ? "rotate-180" : ""
                  }`}
                  strokeWidth={1.75}
                />
              </button>

              {userMenuOpen && (
                <div
                  role="menu"
                  className="surface-elevated absolute right-0 mt-2 w-60 overflow-hidden rounded-2xl p-1.5 animate-fadeIn"
                >
                  <div className="border-b border-slate-100 px-3 py-2.5">
                    <div className="truncate text-[13px] font-semibold text-[#0F172A]">
                      {user?.full_name}
                    </div>
                    <div className="truncate text-[12px] text-slate-500">{user?.email}</div>
                  </div>

                  <div className="py-1">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setUserMenuOpen(false);
                        setConnectModalOpen(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-[13px] font-medium text-slate-700 hover:bg-slate-50 sm:hidden"
                    >
                      <Database className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
                      <span>{isConnected ? "Manage DB" : "Connect DB"}</span>
                    </button>

                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => void handleLogout()}
                      className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-[13px] font-medium text-rose-600 hover:bg-rose-50"
                    >
                      <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} />
                      <span>Sign Out</span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* Studio Body: Collapsible Light Schema Inspector + Main Canvas */}
      <div className="flex min-h-0 flex-1">
        {isWorkspaceRoute && !inspectorCollapsed && (
          <aside className="hidden w-72 shrink-0 border-r border-slate-200/80 bg-white lg:sticky lg:top-16 lg:flex lg:h-[calc(100vh-4rem)] lg:flex-col">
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
          </aside>
        )}

        {/* Mobile Schema Inspector Drawer */}
        {isWorkspaceRoute && mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-slate-950/40 backdrop-blur-xs"
              onClick={() => setMobileOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-slate-200 bg-white shadow-2xl">
              <div className="flex h-14 items-center justify-between border-b border-slate-200/80 px-4">
                <span className="text-[14px] font-semibold text-[#0F172A]">
                  Schema Inspector
                </span>
                <button
                  type="button"
                  onClick={() => setMobileOpen(false)}
                  className="btn-secondary rounded-lg p-1.5"
                  aria-label="Close schema inspector"
                >
                  <X className="h-4 w-4" strokeWidth={1.75} />
                </button>
              </div>
              <SchemaExplorer
                schema={schema}
                isConnected={isConnected}
                isLoading={schemaLoading}
                isRefreshing={schemaRefreshing}
                error={schemaError}
                onRefresh={handleRefreshSchema}
                onInsertIdentifier={handleInsertIdentifier}
                onOpenConnectModal={() => {
                  setMobileOpen(false);
                  setConnectModalOpen(true);
                }}
              />
            </aside>
          </div>
        )}

        <main className="min-w-0 flex-1">
          <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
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
