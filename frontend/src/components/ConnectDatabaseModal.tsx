import { useState, type FormEvent } from "react";
import { Database, Eye, EyeOff, Loader2, PlugZap, Unplug, X } from "lucide-react";
import { ApiError } from "../api/client";
import { connectDatabase, disconnectDatabase } from "../api/database";

interface ConnectDatabaseModalProps {
  isOpen: boolean;
  isConnected: boolean;
  onClose: () => void;
  onConnected: () => Promise<void> | void;
  onDisconnected: () => Promise<void> | void;
}

export function ConnectDatabaseModal({
  isOpen,
  isConnected,
  onClose,
  onConnected,
  onDisconnected,
}: ConnectDatabaseModalProps) {
  const [databaseUrl, setDatabaseUrl] = useState("");
  const [showUri, setShowUri] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const resetAndClose = () => {
    setDatabaseUrl("");
    setShowUri(false);
    setError(null);
    onClose();
  };

  const handleConnect = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      const trimmed = databaseUrl.trim();
      await connectDatabase(trimmed ? { database_url: trimmed } : {});
      setDatabaseUrl("");
      setShowUri(false);
      await onConnected();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to connect to database.");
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
      setError(err instanceof ApiError ? err.message : "Failed to disconnect database.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="connect-db-title"
    >
      <div className="w-full max-w-lg rounded-lg border border-[#E2E8F0] bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-[#0284C7]" strokeWidth={1.75} />
            <h2 id="connect-db-title" className="text-sm font-semibold text-slate-900">
              PostgreSQL / Supabase Connection
            </h2>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <form onSubmit={handleConnect} className="space-y-4 p-5">
          <div>
            <label
              htmlFor="database-url-input"
              className="block text-xs font-semibold text-slate-700"
            >
              Connection URI (leave blank to use server default)
            </label>
            <div className="relative mt-1.5">
              <input
                id="database-url-input"
                type={showUri ? "text" : "password"}
                value={databaseUrl}
                onChange={(e) => setDatabaseUrl(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                placeholder="postgresql://postgres:••••••@host:6543/postgres"
                className="w-full rounded-md border border-[#E2E8F0] bg-white py-2 pr-10 pl-3 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#0EA5E9] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]/30"
              />
              <button
                type="button"
                onClick={() => setShowUri((prev) => !prev)}
                className="absolute inset-y-0 right-2 flex items-center text-slate-400 hover:text-slate-600"
                aria-label={showUri ? "Hide connection URI" : "Show connection URI"}
              >
                {showUri ? (
                  <EyeOff className="h-4 w-4" strokeWidth={1.75} />
                ) : (
                  <Eye className="h-4 w-4" strokeWidth={1.75} />
                )}
              </button>
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500">
              Credentials are transmitted directly to the backend session and are never stored in
              browser storage or exposed in query history.
            </p>
          </div>

          {error && (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-4">
            <div>
              {isConnected && (
                <button
                  type="button"
                  onClick={handleDisconnect}
                  disabled={isSubmitting}
                  className="inline-flex items-center gap-1.5 rounded-md border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 transition hover:bg-rose-100 focus:outline-none focus:ring-2 focus:ring-rose-400 disabled:opacity-50"
                >
                  <Unplug className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>Disconnect</span>
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={resetAndClose}
                disabled={isSubmitting}
                className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSubmitting}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0284C7] px-4 py-1.5 text-xs font-semibold text-white transition hover:bg-[#0369A1] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-50"
              >
                {isSubmitting ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                    <span>Connecting...</span>
                  </>
                ) : (
                  <>
                    <PlugZap className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>Connect Database</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
