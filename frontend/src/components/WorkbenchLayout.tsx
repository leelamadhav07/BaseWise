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
  setSchema: (schema: SchemaResponse | null) => void;
  isConnected: boolean;
  setIsConnected: (connected: boolean) => void;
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
        try {
          const loadedSchema = await fetchSchema();
          setSchema(loadedSchema);
        } catch (err) {
          if (err instanceof ApiError && (err.status === 400 || err.status === 401)) {
            setIsConnected(false);
            setSchema(null);
            setStatusMessage("Not connected");
          } else {
            setSchema(null);
            throw err;
          }
        }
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
      if (err instanceof ApiError && (err.status === 400 || err.status === 401)) {
        setIsConnected(false);
        setSchema(null);
        setSchemaError("Database connection lost. Please reconnect.");
      } else {
        setSchemaError(
          err instanceof ApiError ? err.message : "Failed to refresh schema.",
        );
      }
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
    <div className="flex min-h-screen flex-col bg-white text-[#3A3B3C]">
      {/* Compact 56px Studio Top Bar */}
      <header className="sticky top-0 z-40 h-14 border-b border-[#E5E5E5] bg-white/95 backdrop-blur-md">
        <div className="flex h-full items-center justify-between gap-3 px-4 sm:px-6">
          {/* Left: Inspector Toggle + Brand + Segmented Tabs */}
          <div className="flex min-w-0 items-center gap-3">
            {isWorkspaceRoute && (
              <>
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  className="btn-prisma-secondary inline-flex h-8 w-8 items-center justify-center lg:hidden"
                  aria-label="Open schema inspector"
                >
                  <Menu className="h-4 w-4" strokeWidth={1.75} />
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorCollapsed((prev) => !prev)}
                  className="btn-prisma-secondary hidden h-8 w-8 items-center justify-center lg:inline-flex"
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
              className="inline-flex items-center gap-2 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
            >
              <BrandMark className="h-6 w-6" />
              <span className="font-display hidden text-[16px] font-medium tracking-[-0.015em] text-[#151515] sm:inline">
                BaseWise
              </span>
            </Link>

            {/* #F5F5F5 Segmented Tabs */}
            <nav
              aria-label="Studio navigation"
              className="ml-1 flex items-center gap-1 rounded-lg bg-[#F5F5F5] p-1"
            >
              <NavLink
                to="/workspace"
                end
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F59E0B]/30 ${
                    isActive
                      ? "border-b-2 border-[#F59E0B] bg-white text-[#151515]"
                      : "text-[#646567] hover:text-[#151515]"
                  }`
                }
              >
                <TerminalSquare className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Workbench</span>
              </NavLink>

              <NavLink
                to="/history"
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F59E0B]/30 ${
                    isActive
                      ? "border-b-2 border-[#F59E0B] bg-white text-[#151515]"
                      : "text-[#646567] hover:text-[#151515]"
                  }`
                }
              >
                <History className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>History</span>
              </NavLink>

              <Link
                to="/"
                className="hidden rounded-md px-3 py-1 text-[13px] font-medium text-[#646567] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 md:inline-flex"
              >
                Overview
              </Link>
            </nav>
          </div>

          {/* Right: Live DB Connection Pill + Connect + User Menu */}
          <div className="flex items-center gap-2.5">
            <div
              title={statusMessage}
              className="hidden items-center gap-2 rounded-full border border-[#E5E5E5] bg-[#F4F7F7] px-3 py-1 text-[12px] font-medium text-[#151515] sm:inline-flex"
            >
              <span className="relative flex h-2 w-2">
                {isConnected && (
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#00BBCB] opacity-70" />
                )}
                <span
                  className={`relative inline-flex h-2 w-2 rounded-full ${
                    isConnected ? "bg-[#00BBCB]" : "bg-[#DBDBDB]"
                  }`}
                />
              </span>
              <span>{isConnected ? "Postgres Connected" : "Not Connected"}</span>
            </div>

            <button
              type="button"
              onClick={() => setConnectModalOpen(true)}
              className={`inline-flex items-center gap-1.5 px-4 py-1.5 text-[13px] ${
                isConnected
                  ? "btn-prisma-secondary rounded-full"
                  : "btn-prisma-primary rounded-full shadow-[0_6px_18px_-6px_rgba(245,158,11,0.35)]"
              }`}
            >
              <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span className="hidden md:inline">
                {isConnected ? "Manage DB" : "Connect Database"}
              </span>
            </button>

            {isConnected && (
              <button
                type="button"
                onClick={() => void handleQuickDisconnect()}
                disabled={disconnecting}
                title="Disconnect database"
                aria-label="Disconnect database"
                className="btn-prisma-secondary hidden h-8 w-8 items-center justify-center text-rose-600 hover:border-rose-200 hover:bg-rose-50 sm:inline-flex"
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
                className="btn-prisma-secondary inline-flex items-center gap-1.5 rounded-full py-1 pr-2.5 pl-1"
              >
                <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[#151515] text-[11px] font-medium text-[#F9FAF5]">
                  {initials}
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 text-[#646567] transition-transform ${
                    userMenuOpen ? "rotate-180" : ""
                  }`}
                  strokeWidth={1.75}
                />
              </button>

              {userMenuOpen && (
                <div
                  role="menu"
                  className="surface-hairline absolute right-0 mt-2 w-60 overflow-hidden rounded-xl p-1.5 shadow-xs animate-fadeIn"
                >
                  <div className="border-b border-[#F0F0F0] px-3 py-2.5">
                    <div className="truncate text-[13px] font-semibold text-[#151515]">
                      {user?.full_name}
                    </div>
                    <div className="truncate text-[12px] text-[#646567]">{user?.email}</div>
                  </div>

                  <div className="py-1">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setUserMenuOpen(false);
                        setConnectModalOpen(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[13px] font-medium text-[#3A3B3C] hover:bg-[#F5F5F5] sm:hidden"
                    >
                      <Database className="h-3.5 w-3.5 text-[#646567]" strokeWidth={1.75} />
                      <span>{isConnected ? "Manage DB" : "Connect Database"}</span>
                    </button>

                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => void handleLogout()}
                      className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[13px] font-medium text-rose-600 hover:bg-rose-50"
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

      {/* Studio Body: Collapsible Warm Schema Inspector + Warm Light-Orange Canvas */}
      <div className="relative flex min-h-0 flex-1 bg-gradient-to-br from-[#FFF9F2] via-white to-[#FDF6F0]/70">
        {isWorkspaceRoute && !inspectorCollapsed && (
          <aside className="hidden w-[272px] shrink-0 border-r border-[#E5E5E5] bg-[#FFFBF7] lg:sticky lg:top-14 lg:flex lg:h-[calc(100vh-3.5rem)] lg:flex-col">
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
                  setSchema,
                  isConnected,
                  setIsConnected,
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
