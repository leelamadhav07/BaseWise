import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ChevronDown,
  Database,
  Eye,
  EyeOff,
  Loader2,
  RefreshCw,
  Unplug,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  connectDatabase,
  connectSupabaseProject,
  disconnectDatabase,
  disconnectSupabaseOAuth,
  getSupabaseStatus,
  listSupabaseProjects,
  startSupabaseOAuth,
  type SupabaseProject,
} from "../api/database";

interface ConnectDatabaseModalProps {
  isOpen: boolean;
  isConnected: boolean;
  initialError?: string | null;
  onClose: () => void;
  onConnected: () => Promise<void> | void;
  onDisconnected: () => Promise<void> | void;
}

export function ConnectDatabaseModal({
  isOpen,
  isConnected,
  initialError = null,
  onClose,
  onConnected,
  onDisconnected,
}: ConnectDatabaseModalProps) {
  const [databaseUrl, setDatabaseUrl] = useState("");
  const [showUri, setShowUri] = useState(false);
  const [showManualForm, setShowManualForm] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [supabaseConfigured, setSupabaseConfigured] = useState(false);
  const [supabaseConnected, setSupabaseConnected] = useState(false);
  const [projects, setProjects] = useState<SupabaseProject[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [connectingProjectRef, setConnectingProjectRef] = useState<string | null>(null);

  const loadSupabaseProjects = useCallback(async () => {
    setProjectsLoading(true);
    try {
      const data = await listSupabaseProjects();
      setProjects(data.projects);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not load Supabase projects.",
      );
      setProjects([]);
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    setError(initialError ?? null);
    setShowManualForm(false);
    setDatabaseUrl("");
    setShowUri(false);
    let cancelled = false;
    getSupabaseStatus()
      .then((status) => {
        if (cancelled) return;
        setSupabaseConfigured(Boolean(status.configured));
        setSupabaseConnected(Boolean(status.connected));
        if (status.configured && status.connected) {
          void loadSupabaseProjects();
        } else {
          setProjects([]);
        }
      })
      .catch(() => {
        if (cancelled) return;
        setSupabaseConfigured(false);
        setSupabaseConnected(false);
        setProjects([]);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, initialError, loadSupabaseProjects]);

  const handleSupabaseOAuth = async () => {
    if (!supabaseConfigured || isSubmitting) return;
    setError(null);
    setIsSubmitting(true);
    try {
      const { authorization_url } = await startSupabaseOAuth();
      window.location.assign(authorization_url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start Supabase OAuth.");
      setIsSubmitting(false);
    }
  };

  const handleSupabaseDisconnect = async () => {
    setError(null);
    try {
      await disconnectSupabaseOAuth();
      setSupabaseConnected(false);
      setProjects([]);
      await onDisconnected();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to disconnect Supabase.",
      );
    }
  };

  const handleConnectProject = async (project: SupabaseProject) => {
    setError(null);
    setConnectingProjectRef(project.id);
    try {
      await connectSupabaseProject(project.id, project.name);
      await onConnected();
      onClose();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : `Could not connect to ${project.name}.`,
      );
    } finally {
      setConnectingProjectRef(null);
    }
  };

  if (!isOpen) return null;

  const resetAndClose = () => {
    setDatabaseUrl("");
    setShowUri(false);
    setShowManualForm(false);
    setError(null);
    onClose();
  };

  const handleManualConnect = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const trimmed = databaseUrl.trim();
    if (!trimmed) {
      setError("Enter a PostgreSQL connection string.");
      return;
    }

    setIsSubmitting(true);
    try {
      await connectDatabase({ database_url: trimmed });
      setDatabaseUrl("");
      setShowUri(false);
      setShowManualForm(false);
      await onConnected();
      onClose();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not connect to PostgreSQL. Check your credentials and try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDisconnect = async () => {
    setError(null);
    setIsSubmitting(true);
    try {
      await disconnectDatabase();
      setDatabaseUrl("");
      setShowUri(false);
      await onDisconnected();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to disconnect.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="connect-db-title"
    >
      <div className="w-full max-w-md overflow-hidden rounded-lg border border-[#E5E5E5] bg-white">
        <div className="flex items-center justify-between border-b border-[#E5E5E5] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-[#111111]" strokeWidth={1.75} />
            <h2
              id="connect-db-title"
              className="text-[15px] font-medium tracking-[-0.02em] text-[#111111]"
            >
              Connect database
            </h2>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            className="rounded-md p-1 text-[#666666] hover:bg-[#F4F5F6] hover:text-[#111111]"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="space-y-4 p-5">
          {/* Primary Path: Passwordless Supabase OAuth */}
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="text-[13px] font-medium text-[#111111]">
                  Supabase OAuth
                </div>
                <p className="text-[12px] text-[#666666]">
                  {supabaseConnected
                    ? "Choose a project to connect instantly."
                    : "Sign in with Supabase — no password required."}
                </p>
              </div>
              {supabaseConnected && (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void loadSupabaseProjects()}
                    disabled={projectsLoading}
                    aria-label="Refresh projects"
                    className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[#E5E5E5] bg-white text-[#666666] hover:bg-[#F8F9FA] hover:text-[#111111]"
                  >
                    <RefreshCw
                      className={`h-3 w-3 ${projectsLoading ? "animate-spin" : ""}`}
                      strokeWidth={1.75}
                    />
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleSupabaseDisconnect()}
                    className="rounded-md border border-[#E5E5E5] bg-white px-2.5 py-1 text-[12px] font-medium text-[#666666] hover:bg-[#F8F9FA] hover:text-[#111111]"
                  >
                    Sign out
                  </button>
                </div>
              )}
            </div>

            {!supabaseConnected ? (
              <button
                type="button"
                disabled={!supabaseConfigured || isSubmitting}
                onClick={() => void handleSupabaseOAuth()}
                className="btn-prisma-primary inline-flex h-10 w-full items-center justify-center gap-2 rounded-md text-[13px] font-medium"
              >
                {isSubmitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                ) : (
                  <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
                )}
                <span>Connect Supabase</span>
              </button>
            ) : (
              <div className="max-h-52 space-y-1.5 overflow-y-auto">
                {projectsLoading ? (
                  <div className="flex items-center gap-2 rounded-md border border-[#E5E5E5] bg-[#F8F9FA] px-3 py-2.5 text-[12px] text-[#666666]">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    <span>Loading projects…</span>
                  </div>
                ) : projects.length === 0 ? (
                  <div className="rounded-md border border-[#E5E5E5] bg-[#F8F9FA] px-3 py-2.5 text-[12px] text-[#666666]">
                    No projects found for this account.
                  </div>
                ) : (
                  projects.map((project) => {
                    const busy = connectingProjectRef === project.id;
                    const rawStatus = (project.status || "").toUpperCase();
                    const isPaused =
                      rawStatus.includes("INACTIVE") || rawStatus.includes("PAUS");
                    const isActive = !rawStatus || rawStatus === "ACTIVE_HEALTHY";
                    return (
                      <button
                        key={project.id}
                        type="button"
                        disabled={connectingProjectRef !== null}
                        onClick={() => void handleConnectProject(project)}
                        className="flex w-full items-center justify-between gap-3 rounded-md border border-[#E5E5E5] bg-white px-3 py-2.5 text-left transition-colors hover:border-[#111111] hover:bg-[#F8F9FA] disabled:opacity-60"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span
                              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                                isActive
                                  ? "bg-emerald-500"
                                  : isPaused
                                    ? "bg-amber-500"
                                    : "bg-slate-400"
                              }`}
                            />
                            <span className="truncate text-[13px] font-medium text-[#111111]">
                              {project.name}
                            </span>
                          </div>
                          <div className="mt-0.5 pl-3.5 font-mono text-[11px] text-[#666666]">
                            {project.region || "supabase"}
                            {!isActive && (
                              <span className="ml-2 text-amber-700">
                                · {isPaused ? "Paused" : project.status?.toLowerCase()}
                              </span>
                            )}
                          </div>
                        </div>
                        <span className="shrink-0 text-[12px] font-medium text-[#111111]">
                          {busy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : isPaused ? (
                            <span className="text-amber-700">Paused</span>
                          ) : (
                            "Connect"
                          )}
                        </span>
                      </button>
                    );
                  })
                )}
              </div>
            )}
          </div>

          {error && (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              {error}
            </div>
          )}

          {/* Quiet Collapsible Fallback for Neon / RDS / Local Postgres */}
          <div className="border-t border-[#E5E5E5] pt-3">
            <button
              type="button"
              onClick={() => setShowManualForm((prev) => !prev)}
              className="flex w-full items-center justify-between text-[12px] font-medium text-[#666666] hover:text-[#111111]"
            >
              <span>Use a connection string instead</span>
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform ${
                  showManualForm ? "rotate-180" : ""
                }`}
                strokeWidth={1.75}
              />
            </button>

            {showManualForm && (
              <form onSubmit={handleManualConnect} className="mt-3 space-y-3">
                <div className="relative">
                  <input
                    id="database-url-input"
                    type={showUri ? "text" : "password"}
                    required
                    value={databaseUrl}
                    onChange={(e) => setDatabaseUrl(e.target.value)}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="PostgreSQL URI (Neon, RDS, local)"
                    className="h-9 w-full rounded-md border border-[#E5E5E5] bg-white pr-9 pl-3 font-mono text-[12px] text-[#111111] placeholder:font-sans placeholder:text-[#9CA3AF] focus:border-[#111111] focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowUri((prev) => !prev)}
                    className="absolute inset-y-0 right-2 flex items-center text-[#666666] hover:text-[#111111]"
                    aria-label={showUri ? "Hide input" : "Show input"}
                  >
                    {showUri ? (
                      <EyeOff className="h-3.5 w-3.5" strokeWidth={1.75} />
                    ) : (
                      <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                    )}
                  </button>
                </div>
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="btn-prisma-secondary inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-[12px] font-medium"
                  >
                    {isSubmitting && <Loader2 className="h-3 w-3 animate-spin" />}
                    <span>Connect</span>
                  </button>
                </div>
              </form>
            )}
          </div>

          {isConnected && (
            <div className="flex justify-end border-t border-[#E5E5E5] pt-3">
              <button
                type="button"
                onClick={() => void handleDisconnect()}
                disabled={isSubmitting}
                className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[12px] font-medium text-rose-600 hover:bg-rose-50 disabled:opacity-50"
              >
                <Unplug className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Disconnect active database</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
