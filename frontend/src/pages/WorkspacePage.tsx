import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { useLocation, useOutletContext } from "react-router-dom";
import {
  AlertCircle,
  Cpu,
  Database,
  Loader2,
  MessageSquareText,
  Play,
  RotateCcw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { ApiError } from "../api/client";
import { confirmPendingQuery, executeNaturalQuery } from "../api/query";
import { HitlConfirmationPanel } from "../components/HitlConfirmationPanel";
import { ResultsDataGrid } from "../components/ResultsDataGrid";
import { SqlCodeViewer } from "../components/SqlCodeViewer";
import type { WorkbenchOutletContext } from "../components/WorkbenchLayout";
import type { QueryResponse } from "../types/api";

function formatProviderName(provider?: string): string {
  if (!provider) return "LLM";
  if (provider.toLowerCase() === "groq") return "Groq";
  if (provider.toLowerCase() === "gemini") return "Gemini";
  return provider;
}

export function WorkspacePage() {
  const {
    schema,
    isConnected,
    pendingInsert,
    clearPendingInsert,
    openConnectModal,
  } = useOutletContext<WorkbenchOutletContext>();

  const location = useLocation();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const wasConnectedRef = useRef(isConnected);

  const [question, setQuestion] = useState("");
  const [useContext, setUseContext] = useState(true);
  const [isRunning, setIsRunning] = useState(false);
  const [isConfirming, setIsConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<QueryResponse | null>(null);

  const syncTextareaHeight = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 84), 220)}px`;
  }, []);

  // Clear stale query output immediately if connection drops or resets
  useEffect(() => {
    if (wasConnectedRef.current && !isConnected) {
      setResponse(null);
      setError(null);
    } else if (!wasConnectedRef.current && isConnected) {
      setError(null);
    }
    wasConnectedRef.current = isConnected;
  }, [isConnected]);

  // Pick up rerun response forwarded from HistoryPage
  useEffect(() => {
    const state = location.state as { rerunResponse?: QueryResponse } | null;
    if (state?.rerunResponse) {
      setResponse(state.rerunResponse);
      setQuestion(state.rerunResponse.question);
      setError(null);
      window.history.replaceState({}, document.title);
    }
  }, [location.state]);

  // Insert table/column identifiers clicked in SchemaExplorer
  useEffect(() => {
    if (!pendingInsert) return;
    setQuestion((prev) => {
      const separator = prev.trim().length > 0 && !prev.endsWith(" ") ? " " : "";
      return `${prev}${separator}${pendingInsert.text}`;
    });
    clearPendingInsert();
    textareaRef.current?.focus();
  }, [pendingInsert, clearPendingInsert]);

  useEffect(() => {
    syncTextareaHeight();
  }, [question, syncTextareaHeight]);

  // Global Cmd/Ctrl + K focus shortcut
  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        textareaRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const starterChips = useMemo(() => {
    const tableNames = schema?.tables ? Object.keys(schema.tables) : [];
    if (tableNames.length === 0) {
      return [
        "List all tables in the database",
        "Count rows across main tables",
        "Show the most recent 10 records",
      ];
    }
    const chips: string[] = [];
    if (tableNames[0]) {
      chips.push(`Show first 10 rows from ${tableNames[0]}`);
      chips.push(`Count total records in ${tableNames[0]}`);
    }
    if (tableNames[1]) {
      chips.push(`Summarize ${tableNames[1]} grouped by status or category`);
    }
    return chips.slice(0, 3);
  }, [schema]);

  const submitQuery = useCallback(
    async (promptText?: string) => {
      const targetQuestion = (promptText ?? question).trim();
      if (!isConnected || !targetQuestion || isRunning || isConfirming) return;

      setError(null);
      setIsRunning(true);
      try {
        const res = await executeNaturalQuery({
          question: targetQuestion,
          use_context: useContext,
        });
        setResponse(res);
      } catch (err) {
        setError(
          err instanceof ApiError ? err.message : "Failed to execute query request.",
        );
      } finally {
        setIsRunning(false);
      }
    },
    [isConnected, question, useContext, isRunning, isConfirming],
  );

  const handleFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!isConnected) return;
    void submitQuery();
  };

  const handleTextareaKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      if (!isConnected) return;
      void submitQuery();
    }
  };

  const handleConfirmMutation = async () => {
    if (!response?.confirmation_token) return;
    setError(null);
    setIsConfirming(true);
    try {
      const confirmed = await confirmPendingQuery({
        confirmation_token: response.confirmation_token,
      });
      setResponse(confirmed);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to confirm pending mutation.",
      );
    } finally {
      setIsConfirming(false);
    }
  };

  const handleCancelMutation = () => {
    if (!response) return;
    setResponse({
      ...response,
      requires_confirmation: false,
      confirmation_token: undefined,
      message: "Mutation cancelled before commit. Database was not modified.",
    });
  };

  return (
    <div className="space-y-6">
      {/* Studio Workspace Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="type-workbench-title text-[#0F172A]">SQL Workbench</h1>
          <p className="mt-1 text-[15px] leading-[1.6] text-slate-600">
            Compose natural-language queries or stage AST-guarded updates against your
            connected PostgreSQL schema.
          </p>
        </div>

        {!isConnected && (
          <button
            type="button"
            onClick={openConnectModal}
            className="btn-obsidian btn-shimmer inline-flex items-center gap-2 rounded-full px-4 py-2 text-[14px] font-medium"
          >
            <Database className="h-4 w-4" strokeWidth={1.75} />
            <span>Connect PostgreSQL Database</span>
          </button>
        )}
      </div>

      {/* Elevated Command Composer Card */}
      <form
        onSubmit={handleFormSubmit}
        className="surface-elevated overflow-hidden rounded-2xl"
      >
        <div className="p-5">
          <label htmlFor="query-composer" className="sr-only">
            Ask a database question
          </label>
          <textarea
            ref={textareaRef}
            id="query-composer"
            rows={3}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={handleTextareaKeyDown}
            placeholder={
              isConnected
                ? "Ask in plain English (e.g., Show top 10 customers by total order value)..."
                : "Connect a PostgreSQL database to inspect schemas and run queries..."
            }
            className="min-h-[84px] w-full resize-none border-0 bg-transparent text-[16px] leading-[1.6] text-[#0F172A] placeholder:text-slate-400 focus:outline-none"
          />

          {/* Dynamic Starter Chips */}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {starterChips.map((chip) => (
              <button
                key={chip}
                type="button"
                disabled={!isConnected}
                onClick={() => {
                  if (!isConnected) return;
                  setQuestion(chip);
                  textareaRef.current?.focus();
                }}
                className="rounded-full border border-slate-200/90 bg-[#F8FAFC] px-3 py-1 text-[12px] font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50/70 hover:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:border-slate-200/90 disabled:hover:bg-[#F8FAFC] disabled:hover:text-slate-600"
              >
                {chip}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 bg-[#F8FAFC] px-5 py-3">
          {/* Electric Indigo Multi-Turn Context Pill Toggle */}
          <button
            type="button"
            role="switch"
            aria-checked={useContext}
            disabled={!isConnected}
            onClick={() => setUseContext((prev) => !prev)}
            className="inline-flex items-center gap-2.5 rounded-full py-1 pr-2 text-[13px] font-medium text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span
              className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
                useContext ? "bg-indigo-600" : "bg-slate-300"
              }`}
            >
              <span
                className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow-xs transition-transform ${
                  useContext ? "translate-x-4.5" : "translate-x-1"
                }`}
              />
            </span>
            <span>Multi-turn context (last 3 queries)</span>
          </button>

          <div className="flex items-center gap-3">
            <span className="hidden rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-slate-400 sm:inline-block">
              ⌘ + Enter
            </span>

            <button
              type="submit"
              disabled={!isConnected || !question.trim() || isRunning || isConfirming}
              title={!isConnected ? "Connect a PostgreSQL database first" : undefined}
              className="btn-obsidian btn-shimmer inline-flex items-center gap-2 rounded-full px-5 py-2 text-[14px] font-semibold"
            >
              {isRunning ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                  <span>Executing...</span>
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" strokeWidth={1.75} />
                  <span>Run Query</span>
                </>
              )}
            </button>
          </div>
        </div>
      </form>

      {/* Network / API Error Banner */}
      {error && (
        <div className="animate-fadeIn flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-[14px] text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" strokeWidth={1.75} />
          <div>
            <div className="font-semibold">Request Failed</div>
            <div className="mt-0.5">{error}</div>
          </div>
        </div>
      )}

      {/* Loading State */}
      {isRunning && (
        <div className="surface-card animate-fadeIn flex items-center gap-3 rounded-2xl px-5 py-6 text-[15px] text-slate-600">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-600" strokeWidth={1.75} />
          <span>Generating SQL, scoring AST safety, and querying PostgreSQL...</span>
        </div>
      )}

      {/* Segmented / Split Output Studio */}
      {!isRunning && response && (
        <div className="animate-fadeIn space-y-5">
          {response.requires_confirmation ? (
            <HitlConfirmationPanel
              response={response}
              isConfirming={isConfirming}
              onConfirm={handleConfirmMutation}
              onCancel={handleCancelMutation}
            />
          ) : (
            <>
              {/* Blocked or Execution-Error Notice */}
              {(!response.safe || (!response.result && response.message)) && (
                <div
                  className={`flex items-start gap-3 rounded-2xl border px-4 py-3.5 text-[14px] ${
                    !response.safe
                      ? "border-rose-300 bg-rose-50 text-rose-800"
                      : "border-amber-200 bg-amber-50 text-amber-900"
                  }`}
                >
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <div>
                    <div className="font-semibold">
                      {!response.safe ? "Query Blocked by AST Safety Guard" : "Execution Notice"}
                    </div>
                    <div className="mt-0.5">{response.message}</div>
                  </div>
                </div>
              )}

              {/* Natural-Language Answer Banner + Telemetry */}
              {(response.answer || response.llm_provider || response.retries_used > 0) && (
                <div className="surface-card rounded-2xl p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 pb-3">
                    <div className="flex items-center gap-2 text-[12px] font-semibold tracking-wider text-slate-600 uppercase">
                      <MessageSquareText className="h-4 w-4 text-indigo-600" strokeWidth={1.75} />
                      <span>Answer Summary</span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 font-mono text-[12px] tabular-nums">
                      {response.llm_provider && (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 font-medium text-indigo-700">
                          <Cpu className="h-3 w-3" strokeWidth={1.75} />
                          <span>
                            {formatProviderName(response.llm_provider)}
                            {response.llm_model ? ` · ${response.llm_model}` : ""}
                          </span>
                        </span>
                      )}
                      {response.retries_used > 0 && (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800">
                          <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
                          <span>
                            Self-corrected ({response.retries_used}{" "}
                            {response.retries_used === 1 ? "retry" : "retries"})
                          </span>
                        </span>
                      )}
                      {response.result?.execution_time_ms !== undefined &&
                        response.result?.execution_time_ms !== null && (
                          <span className="rounded-md border border-slate-200 bg-[#F8FAFC] px-2.5 py-0.5 text-slate-600">
                            {response.result.execution_time_ms.toFixed(1)} ms
                          </span>
                        )}
                    </div>
                  </div>

                  {response.answer ? (
                    <p className="mt-3.5 text-[15px] leading-[1.6] text-[#0F172A]">
                      {response.answer}
                    </p>
                  ) : (
                    <p className="mt-3.5 text-[14px] text-slate-500">
                      Natural-language summary unavailable; inspect the SQL and result grid below.
                    </p>
                  )}
                </div>
              )}

              {/* Generated SQL Viewer */}
              {response.sql && (
                <SqlCodeViewer
                  sql={response.sql}
                  safe={response.safe}
                  riskScore={response.risk_score}
                  riskLevel={response.risk_level}
                />
              )}

              {/* Results Grid */}
              {response.result && <ResultsDataGrid result={response.result} />}
            </>
          )}
        </div>
      )}

      {/* Calm Empty State */}
      {!isRunning && !response && !error && (
        <div className="surface-card rounded-2xl px-6 py-12 text-center">
          {!isConnected ? (
            <>
              <span className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-200 bg-[#F8FAFC] text-indigo-600">
                <Database className="h-5 w-5" strokeWidth={1.75} />
              </span>
              <h2 className="mt-4 text-[17px] font-semibold tracking-tight text-[#0F172A]">
                Connect a PostgreSQL Database
              </h2>
              <p className="mx-auto mt-2 max-w-md text-[15px] leading-[1.6] text-slate-600">
                Attach your PostgreSQL or Supabase URI to inspect live schemas and run
                AST-guarded natural-language queries.
              </p>
              <button
                type="button"
                onClick={openConnectModal}
                className="btn-obsidian btn-shimmer mt-5 inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-[14px] font-semibold"
              >
                <Database className="h-4 w-4" strokeWidth={1.75} />
                <span>Connect PostgreSQL Database</span>
              </button>
            </>
          ) : (
            <>
              <span className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-200 bg-[#F8FAFC] text-indigo-600">
                <Sparkles className="h-5 w-5" strokeWidth={1.75} />
              </span>
              <h2 className="mt-4 text-[17px] font-semibold tracking-tight text-[#0F172A]">
                Ready for Natural-Language SQL
              </h2>
              <p className="mx-auto mt-2 max-w-md text-[15px] leading-[1.6] text-slate-600">
                Select a starter prompt above or click any table or column in the Schema
                Inspector. All generated SQL passes SQLGlot AST risk scoring before execution.
              </p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
