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

  const [question, setQuestion] = useState("");
  const [useContext, setUseContext] = useState(true);
  const [isRunning, setIsRunning] = useState(false);
  const [isConfirming, setIsConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<QueryResponse | null>(null);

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
      if (!targetQuestion || isRunning || isConfirming) return;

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
    [question, useContext, isRunning, isConfirming],
  );

  const handleFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitQuery();
  };

  const handleTextareaKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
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
    <div className="space-y-5">
      {/* Compact Workspace Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-900">
            Natural-Language SQL Workbench
          </h1>
          <p className="text-xs text-slate-500">
            Ask questions or request guarded data updates against your connected PostgreSQL schema.
          </p>
        </div>

        {!isConnected && (
          <button
            type="button"
            onClick={openConnectModal}
            className="inline-flex items-center gap-1.5 rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 transition hover:bg-amber-100"
          >
            <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
            <span>Connect Database</span>
          </button>
        )}
      </div>

      {/* Natural-Language Query Composer */}
      <form
        onSubmit={handleFormSubmit}
        className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-xs"
      >
        <div className="p-4">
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
            placeholder="Ask in plain English (e.g., Show top 10 customers by total order value)..."
            className="w-full resize-y border-0 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
          />

          {/* Dynamic Starter Chips */}
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {starterChips.map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => {
                  setQuestion(chip);
                  textareaRef.current?.focus();
                }}
                className="rounded-md border border-[#E2E8F0] bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-600 transition hover:border-sky-300 hover:bg-sky-50/70 hover:text-sky-800"
              >
                {chip}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0] bg-slate-50/80 px-4 py-2.5">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-600 select-none">
            <input
              type="checkbox"
              checked={useContext}
              onChange={(e) => setUseContext(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 text-[#0284C7] focus:ring-[#0EA5E9]"
            />
            <span>Multi-turn context (last 3 queries)</span>
          </label>

          <button
            type="submit"
            disabled={!question.trim() || isRunning || isConfirming}
            className="inline-flex items-center gap-2 rounded-md bg-[#0284C7] px-4 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-[#0369A1] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-50"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                <span>Executing...</span>
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Run Query</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Network / API Error Banner */}
      {error && (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" strokeWidth={1.75} />
          <div>
            <div className="font-semibold">Request Failed</div>
            <div className="mt-0.5">{error}</div>
          </div>
        </div>
      )}

      {/* Loading State */}
      {isRunning && (
        <div className="flex items-center gap-3 rounded-lg border border-[#E2E8F0] bg-white px-4 py-6 text-sm text-slate-600">
          <Loader2 className="h-4 w-4 animate-spin text-[#0284C7]" strokeWidth={1.75} />
          <span>Generating SQL, scoring AST safety, and querying database...</span>
        </div>
      )}

      {/* Query Response Area */}
      {!isRunning && response && (
        <div className="space-y-4">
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
                  className={`flex items-start gap-2.5 rounded-lg border px-4 py-3 text-xs ${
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

              {/* Answer Summary + Telemetry */}
              {(response.answer || response.llm_provider || response.retries_used > 0) && (
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 shadow-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
                    <div className="flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-700 uppercase">
                      <MessageSquareText className="h-4 w-4 text-[#0284C7]" strokeWidth={1.75} />
                      <span>Answer Summary</span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                      {response.llm_provider && (
                        <span className="inline-flex items-center gap-1 rounded border border-sky-200 bg-sky-50 px-2 py-0.5 font-medium text-sky-800">
                          <Cpu className="h-3 w-3" strokeWidth={1.75} />
                          <span>
                            {formatProviderName(response.llm_provider)}
                            {response.llm_model ? ` · ${response.llm_model}` : ""}
                          </span>
                        </span>
                      )}
                      {response.retries_used > 0 && (
                        <span className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-medium text-amber-800">
                          <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
                          <span>
                            Self-corrected ({response.retries_used}{" "}
                            {response.retries_used === 1 ? "retry" : "retries"})
                          </span>
                        </span>
                      )}
                      {response.result?.execution_time_ms !== undefined &&
                        response.result?.execution_time_ms !== null && (
                          <span className="rounded border border-[#E2E8F0] bg-slate-50 px-2 py-0.5 text-slate-600">
                            {response.result.execution_time_ms.toFixed(1)} ms
                          </span>
                        )}
                    </div>
                  </div>

                  {response.answer ? (
                    <p className="mt-3 text-sm leading-relaxed text-slate-800">
                      {response.answer}
                    </p>
                  ) : (
                    <p className="mt-3 text-xs text-slate-500">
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

      {/* Initial Empty State */}
      {!isRunning && !response && !error && (
        <div className="rounded-lg border border-dashed border-[#CBD5E1] bg-white/70 px-6 py-10 text-center">
          <Sparkles className="mx-auto h-6 w-6 text-slate-400" strokeWidth={1.5} />
          <h2 className="mt-2.5 text-sm font-semibold text-slate-800">
            Ready for Natural-Language SQL
          </h2>
          <p className="mx-auto mt-1 max-w-md text-xs text-slate-500">
            Select a starter prompt above or click any table/column in the Schema Explorer to
            compose a query. All generated SQL passes SQLGlot AST risk scoring before execution.
          </p>
        </div>
      )}
    </div>
  );
}
