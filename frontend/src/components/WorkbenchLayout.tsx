import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  ChevronDown,
  Database,
  History,
  Loader2,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  TerminalSquare,
  Unplug,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useDatabase } from "../context/DatabaseContext";
import { BrandMark } from "./BrandMark";
import { ConnectDatabaseModal } from "./ConnectDatabaseModal";
import { SchemaExplorer } from "./SchemaExplorer";

export interface WorkbenchOutletContext {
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

  const {
    isConnected,
    isChecking,
    connectionMeta,
    schema,
    schemaLoading,
    refreshStatus,
    refreshSchema,
    disconnect,
  } = useDatabase();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [supabaseOAuthError, setSupabaseOAuthError] = useState<string | null>(null);
  const [disconnecting, setDisconnecting] = useState(false);
  const [schemaRefreshing, setSchemaRefreshing] = useState(false);
  const [schemaError, setSchemaError] = useState<string | null>(null);
  const [pendingInsert, setPendingInsert] = useState<{ text: string; seq: number } | null>(
    null,
  );

  const providerLabel =
    connectionMeta?.provider === "supabase" ? "Supabase" : "PostgreSQL";
  const modeLabel = connectionMeta?.mode === "oauth" ? "OAuth" : "Direct";
  const dbLabel = connectionMeta?.database ?? providerLabel;
  const statusMessage = isConnected
    ? `Connected to ${dbLabel} (${providerLabel} · ${modeLabel})`
    : isChecking
      ? "Checking database connection"
      : "Not connected";

  const isWorkspaceRoute = location.pathname === "/workspace";

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const supabaseParam = params.get("supabase");
    if (supabaseParam === "connected" || supabaseParam === "error") {
      if (supabaseParam === "error") {
        setSupabaseOAuthError(
          params.get("reason") || "Supabase OAuth authorization failed. Please try again.",
        );
      } else {
        setSupabaseOAuthError(null);
      }
      setConnectModalOpen(true);
      params.delete("supabase");
      params.delete("reason");
      const nextSearch = params.toString();
      navigate(
        { pathname: location.pathname, search: nextSearch ? `?${nextSearch}` : "" },
        { replace: true },
      );
    }
  }, [location.pathname, location.search, navigate]);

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

  const handleRefreshSchema = useCallback(async () => {
    setSchemaRefreshing(true);
    setSchemaError(null);
    try {
      await refreshSchema();
    } catch (err) {
      setSchemaError(err instanceof ApiError ? err.message : "Failed to refresh schema.");
    } finally {
      setSchemaRefreshing(false);
    }
  }, [refreshSchema]);

  const handleConnected = useCallback(async () => {
    setSchemaError(null);
    await refreshStatus();
  }, [refreshStatus]);

  const handleDisconnected = useCallback(async () => {
    setPendingInsert(null);
    setSchemaError(null);
    await refreshStatus();
  }, [refreshStatus]);

  const handleQuickDisconnect = useCallback(async () => {
    if (disconnecting) return;
    setDisconnecting(true);
    try {
      await disconnect();
      setPendingInsert(null);
    } catch (err) {
      setSchemaError(
        err instanceof ApiError ? err.message : "Failed to disconnect database.",
      );
    } finally {
      setDisconnecting(false);
    }
  }, [disconnecting, disconnect]);

  const handleLogout = useCallback(async () => {
    setUserMenuOpen(false);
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
      {/* Clean 56px Flat Hairline Top Bar */}
      <header className="sticky top-0 z-40 h-14 border-b border-[#E5E5E5] bg-white">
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
            {/* Single Clean Connection Status Pill */}
            {isConnected ? (
              <button
                type="button"
                onClick={() => setConnectModalOpen(true)}
                title={statusMessage}
                className="hidden items-center gap-2 rounded-md border border-[#E5E5E5] bg-[#F8F9FA] px-2.5 py-1 text-[12px] font-medium text-[#111111] hover:border-[#D4D4D8] sm:inline-flex"
              >
                <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                <span className="max-w-[140px] truncate">{dbLabel}</span>
                <span className="rounded border border-[#E5E5E5] bg-white px-1.5 py-px font-mono text-[10px] font-normal text-[#666666]">
                  {providerLabel}
                </span>
                <span className="font-mono text-[10px] font-normal text-[#666666]">
                  {modeLabel}
                </span>
              </button>
            ) : isChecking ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-[#E5E5E5] bg-[#F8F9FA] px-2.5 py-1 text-[12px] font-medium text-[#666666]">
                <Loader2 className="h-3 w-3 animate-spin" strokeWidth={1.75} />
                <span>Checking…</span>
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setConnectModalOpen(true)}
                className="btn-prisma-primary inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px]"
              >
                <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Connect</span>
              </button>
            )}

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

      {/* Studio Body: Flat Clean Workspace Canvas */}
      <div className="relative flex min-h-0 flex-1 bg-[#F8F9FA]">
        {isWorkspaceRoute && !inspectorCollapsed && (
          <aside className="hidden w-[264px] shrink-0 border-r border-[#E5E5E5] bg-white lg:sticky lg:top-14 lg:flex lg:h-[calc(100vh-3.5rem)] lg:flex-col">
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
        initialError={supabaseOAuthError}
        onClose={() => {
          setSupabaseOAuthError(null);
          setConnectModalOpen(false);
        }}
        onConnected={handleConnected}
        onDisconnected={handleDisconnected}
      />
    </div>
  );
}
