import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactElement,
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
  Table2,
  TrendingUp,
  Unplug,
} from "lucide-react";
import { ApiError } from "../api/client";
import { confirmPendingQuery, executeNaturalQuery } from "../api/query";
import { HitlConfirmationPanel } from "../components/HitlConfirmationPanel";
import { ResultChart } from "../components/ResultChart";
import { ResultsDataGrid } from "../components/ResultsDataGrid";
import { SqlCodeViewer } from "../components/SqlCodeViewer";
import type { WorkbenchOutletContext } from "../components/WorkbenchLayout";
import { useDatabase } from "../context/DatabaseContext";
import type { QueryResponse } from "../types/api";

function formatProviderName(provider?: string): string {
  if (!provider) return "LLM";
  if (provider.toLowerCase() === "groq") return "Groq";
  if (provider.toLowerCase() === "gemini") return "Gemini";
  return provider;
}

/**
 * Render an answer summary safely without dangerouslySetInnerHTML.
 * Parses **bold**, bullet points (- / *), and numbered lists (1. / 2. / 3.)
 * into properly aligned React JSX.
 */
function renderAnswerSummary(answer: string): ReactElement {
  const lines = answer.split("\n");
  const nodes: ReactElement[] = [];
  let currentList: "ul" | "ol" | null = null;
  let listItems: ReactElement[] = [];

  const flushList = () => {
    if (!currentList || listItems.length === 0) return;
    nodes.push(
      currentList === "ul" ? (
        <ul className="list-disc pl-6 space-y-1.5 text-[#151515] leading-relaxed mt-2">
          {listItems}
        </ul>
      ) : (
        <ol className="list-decimal pl-6 space-y-1.5 text-[#151515] leading-relaxed mt-2">
          {listItems}
        </ol>
      ),
    );
    currentList = null;
    listItems = [];
  };

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();
    const bulletMatch = trimmed.match(/^[-*]\s+(.*)$/);
    const numberMatch = trimmed.match(/^\d+\.\s+(.*)$/);

    if (bulletMatch || numberMatch) {
      // Flush any pending intro paragraph before starting a list.
      flushList();
      currentList = bulletMatch ? "ul" : "ol";
      const content = (bulletMatch?.[1] ?? numberMatch?.[1] ?? "").trim();
      listItems.push(
        <li key={nodes.length + listItems.length} className="mb-1">
          {renderInlineBold(content)}
        </li>,
      );
    } else {
      // Flush the list when hitting a non-list line.
      flushList();
      currentList = null;
      if (trimmed.length > 0) {
        nodes.push(
          <p key={nodes.length} className="text-[#151515] leading-relaxed mb-2">
            {renderInlineBold(trimmed)}
          </p>,
        );
      }
    }
  }
  flushList();

  return <div className="space-y-3">{nodes}</div>;
}

/**
 * Render inline **bold** markdown into <strong> elements without dangerouslySetInnerHTML.
 */
function renderInlineBold(text: string): (string | ReactElement)[] {
  const parts = text.split(/\*\*(.+?)\*\*/);
  const nodes: (string | ReactElement)[] = [];
  parts.forEach((part, idx) => {
    if (part.length === 0) return;
    if (idx % 2 === 1) {
      nodes.push(<strong key={idx} className="font-semibold">{part}</strong>);
    } else {
      nodes.push(part);
    }
  });
  return nodes;
}

export function WorkspacePage() {
  const { pendingInsert, clearPendingInsert, openConnectModal } =
    useOutletContext<WorkbenchOutletContext>();
  const {
    isConnected,
    isChecking,
    connectionMeta,
    schema,
    refreshStatus,
    disconnect,
  } = useDatabase();

  const location = useLocation();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const wasConnectedRef = useRef(isConnected);

  const [question, setQuestion] = useState("");
  const [useContext, setUseContext] = useState(true);
  const [isRunning, setIsRunning] = useState(false);
  const [isConfirming, setIsConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<QueryResponse | null>(null);
  const [resultsView, setResultsView] = useState<"table" | "chart">("table");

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

  // Pick up rerun response forwarded from HistoryPage (only when connected)
  useEffect(() => {
    const state = location.state as { rerunResponse?: QueryResponse } | null;
    if (state?.rerunResponse) {
      if (isConnected) {
        setResponse(state.rerunResponse);
        setQuestion(state.rerunResponse.question);
        setError(null);
        setResultsView("table");
      }
      window.history.replaceState({}, document.title);
    }
  }, [location.state, isConnected]);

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

  const handleConnectionLoss = useCallback(async () => {
    await refreshStatus();
  }, [refreshStatus]);

  const submitQuery = useCallback(
    async (promptText?: string) => {
      const targetQuestion = (promptText ?? question).trim();
      if (!isConnected || !targetQuestion || isRunning || isConfirming) return;

      setError(null);
      // Clear stale results immediately when a new Run Query starts, so a
      // previous ANSWER SUMMARY / Generated SQL / QUERY RESULTS never linger
      // beneath a new Request Failed banner.
      setResponse(null);
      setResultsView("table");
      setIsRunning(true);
      try {
        const res = await executeNaturalQuery({
          question: targetQuestion,
          use_context: useContext,
        });
        setResponse(res);
      } catch (err) {
        setResponse(null);
        if (err instanceof ApiError && (err.status === 400 || err.status === 401)) {
          await handleConnectionLoss();
        }
        setError(
          err instanceof ApiError ? err.message : "Failed to execute query request.",
        );
      } finally {
        setIsRunning(false);
      }
    },
    [isConnected, question, useContext, isRunning, isConfirming, handleConnectionLoss],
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
      setResultsView("table");
    } catch (err) {
      setResponse(null);
      if (err instanceof ApiError && (err.status === 400 || err.status === 401)) {
        await handleConnectionLoss();
      }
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
          <h1 className="type-workbench-title">SQL Workbench</h1>
          <p className="mt-1 text-[15px] leading-[1.6] text-[#646567]">
            Compose natural-language queries or stage AST-guarded updates against your
            connected PostgreSQL schema.
          </p>
        </div>

        {isConnected ? (
          <div className="inline-flex items-center gap-2 rounded-full border border-[#E5E5E5] bg-[#F4F7F7] px-3 py-1.5 text-[13px] font-medium text-[#151515]">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" />
            </span>
            <span className="max-w-[180px] truncate">
              {connectionMeta?.database ?? connectionMeta?.host ?? "Postgres"}
            </span>
            {connectionMeta?.tableCount !== null &&
              connectionMeta?.tableCount !== undefined && (
                <span className="rounded border border-[#E5E5E5] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#646567] tabular-nums">
                  {connectionMeta.tableCount}{" "}
                  {connectionMeta.tableCount === 1 ? "table" : "tables"}
                </span>
              )}
            <button
              type="button"
              onClick={() => void disconnect()}
              title="Disconnect database"
              aria-label="Disconnect database"
              className="ml-0.5 rounded-full p-1 text-rose-600 transition-colors hover:bg-rose-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-300"
            >
              <Unplug className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>
        ) : isChecking ? (
          <span className="inline-flex animate-pulse items-center gap-1.5 rounded-full border border-[#E5E5E5] bg-[#F4F7F7] px-3 py-1.5 text-[13px] font-medium text-[#646567]">
            <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
            <span>Checking connection...</span>
          </span>
        ) : (
          <button
            type="button"
            onClick={openConnectModal}
            className="btn-prisma-primary inline-flex items-center gap-2 rounded-full px-5 py-2 text-[14px] shadow-[0_8px_22px_-6px_rgba(245,158,11,0.32),0_2px_6px_rgba(0,0,0,0.14)]"
          >
            <Database className="h-4 w-4" strokeWidth={1.75} />
            <span>Connect Database</span>
          </button>
        )}
      </div>

      {/* Crisp White Query Composer with Warm Rim */}
      <form
        onSubmit={handleFormSubmit}
        className="overflow-hidden rounded-2xl border border-[#E5E5E5] bg-white shadow-[0_8px_30px_-14px_rgba(245,158,11,0.18)]"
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
            className="min-h-[84px] w-full resize-none border-0 bg-transparent text-[16px] leading-[1.6] text-[#151515] placeholder:text-[#646567]/60 focus:outline-none"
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
                className="rounded-full border border-[#E5E5E5] bg-[#FFFBF7] px-3 py-1 text-[12px] font-medium text-[#3A3B3C] transition-colors hover:border-[#F59E0B]/50 hover:bg-[#FFF5EB] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F59E0B]/30 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {chip}
              </button>
            ))}
          </div>

          {!isConnected && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#F3E2CE] bg-gradient-to-r from-[#FFF5EB] via-[#FDF9F3] to-[#F4F7F7] px-3.5 py-2.5 text-[13px] text-[#3A3B3C]">
              <span>Connect a database first to execute or re-run queries.</span>
              <button
                type="button"
                onClick={openConnectModal}
                className="font-medium text-[#151515] underline decoration-[#F59E0B] decoration-2 underline-offset-4 hover:text-[#3A3B3C]"
              >
                Connect Database
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E5E5] bg-[#FFFBF7] px-5 py-3">
          {/* Multi-Turn Context Switch */}
          <button
            type="button"
            role="switch"
            aria-checked={useContext}
            disabled={!isConnected}
            onClick={() => setUseContext((prev) => !prev)}
            className="inline-flex items-center gap-2.5 rounded-lg py-1 pr-2 text-[13px] font-medium text-[#3A3B3C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span
              className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
                useContext ? "bg-[#00BBCB]" : "bg-[#DBDBDB]"
              }`}
            >
              <span
                className={`inline-block h-3.5 w-3.5 rounded-full bg-white transition-transform ${
                  useContext ? "translate-x-4.5" : "translate-x-1"
                }`}
              />
            </span>
            <span>Multi-turn context (last 3 queries)</span>
          </button>

          <div className="flex items-center gap-3">
            <span className="hidden rounded border border-[#E5E5E5] bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-[#646567] sm:inline-block">
              ⌘ + Enter
            </span>

            <button
              type="submit"
              disabled={!isConnected || !question.trim() || isRunning || isConfirming}
              title={!isConnected ? "Connect a database first to execute or re-run queries." : undefined}
              className="btn-prisma-primary inline-flex items-center gap-2 rounded-full px-5 py-2 text-[14px] shadow-[0_6px_18px_-6px_rgba(245,158,11,0.35)]"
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

      {/* Loading Skeletons */}
      {isRunning && (
        <div className="animate-fadeIn space-y-4" aria-busy="true" aria-label="Running query">
          <div className="animate-pulse rounded-2xl border border-[#E5E5E5] bg-white p-5">
            <div className="flex items-center gap-2.5">
              <Loader2 className="h-4 w-4 animate-spin text-[#00BBCB]" strokeWidth={1.75} />
              <span className="text-[14px] font-medium text-[#3A3B3C]">
                Generating SQL, scoring AST safety, and querying PostgreSQL...
              </span>
            </div>
            <div className="mt-4 space-y-2.5">
              <div className="h-3 w-3/4 rounded bg-[#F0F0F0]" />
              <div className="h-3 w-full rounded bg-[#F4F7F7]" />
              <div className="h-3 w-2/3 rounded bg-[#F4F7F7]" />
            </div>
          </div>
          <div className="animate-pulse rounded-2xl border border-[#2A2D37] bg-[#16181D] p-5">
            <div className="h-3 w-1/2 rounded bg-white/10" />
            <div className="mt-3 h-3 w-3/4 rounded bg-white/5" />
            <div className="mt-2 h-3 w-2/3 rounded bg-white/5" />
          </div>
          <div className="animate-pulse rounded-xl border border-[#E5E5E5] bg-white p-4">
            <div className="h-3 w-1/3 rounded bg-[#F0F0F0]" />
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              {[0, 1, 2].map((index) => (
                <div key={index} className="h-8 rounded bg-[#F4F7F7]" />
              ))}
            </div>
          </div>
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

              {/* Answer Summary Box (Warm Pastel Gradient) */}
              {(response.answer || response.llm_provider || response.retries_used > 0) && (
                <div className="rounded-2xl border border-[#E5E5E5] bg-gradient-to-br from-[#FFF9F2] via-white to-[#F4F7F7] p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5E5] pb-3">
                    <div className="flex items-center gap-2 font-mono text-[12px] font-medium tracking-wider text-[#151515] uppercase">
                      <MessageSquareText className="h-4 w-4 text-[#00BBCB]" strokeWidth={1.75} />
                      <span>Answer Summary</span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 font-mono text-[12px] tabular-nums">
                      {response.route && (
                        <span className="rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-medium text-[#151515]">
                          {response.route}
                        </span>
                      )}
                      {response.llm_provider && (
                        <span className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-medium text-[#151515]">
                          <Cpu className="h-3 w-3 text-[#00BBCB]" strokeWidth={1.75} />
                          <span>
                            {formatProviderName(response.llm_provider)}
                            {response.llm_model ? ` · ${response.llm_model}` : ""}
                          </span>
                        </span>
                      )}
                      {response.retries_used > 0 && (
                        <span className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-medium text-[#151515]">
                          <RotateCcw className="h-3 w-3 text-[#00BBCB]" strokeWidth={1.75} />
                          <span>
                            Self-corrected ({response.retries_used}{" "}
                            {response.retries_used === 1 ? "retry" : "retries"})
                          </span>
                        </span>
                      )}
                      {response.result?.execution_time_ms !== undefined &&
                        response.result?.execution_time_ms !== null && (
                          <span className="rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 text-[#646567]">
                            {response.result.execution_time_ms.toFixed(1)} ms
                          </span>
                        )}
                    </div>
                  </div>

                  {response.answer ? (
                    <div className="mt-3.5">
                      {renderAnswerSummary(response.answer)}
                    </div>
                  ) : (
                    <p className="mt-3.5 text-[14px] text-[#646567]">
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
                  confidence={response.confidence}
                  confidenceLabel={response.confidence_label}
                  confidenceTrace={response.confidence_trace}
                />
              )}

              {/* Results View Toggle + Chart / Table */}
              {response.result && (
                <div className="space-y-3">
                  {response.chart_spec && (
                    <div className="flex justify-end">
                      <div className="inline-flex items-center rounded-full border border-[#E5E5E5] bg-[#FBFBFB] p-0.5 font-mono text-[12px] font-medium">
                        <button
                          type="button"
                          onClick={() => setResultsView("table")}
                          aria-pressed={resultsView === "table"}
                          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 transition-colors ${
                            resultsView === "table"
                              ? "bg-[#151515] text-white shadow-sm"
                              : "text-[#646567] hover:text-[#151515]"
                          }`}
                        >
                          <Table2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                          <span>Table View</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setResultsView("chart")}
                          aria-pressed={resultsView === "chart"}
                          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 transition-colors ${
                            resultsView === "chart"
                              ? "bg-[#00BBCB] text-white shadow-sm"
                              : "text-[#646567] hover:text-[#151515]"
                          }`}
                        >
                          <TrendingUp className="h-3.5 w-3.5" strokeWidth={1.75} />
                          <span>Chart View</span>
                        </button>
                      </div>
                    </div>
                  )}

                  {response.chart_spec && resultsView === "chart" ? (
                    <ResultChart spec={response.chart_spec} result={response.result} />
                  ) : (
                    <ResultsDataGrid result={response.result} />
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* Connection Checking Skeleton */}
      {!isRunning && !response && !error && isChecking && !isConnected && (
        <div
          className="animate-pulse space-y-4 rounded-2xl border border-[#E5E5E5] bg-white p-6"
          aria-busy="true"
          aria-label="Checking database connection"
        >
          <div className="flex items-center gap-3">
            <div className="h-11 w-11 rounded-xl bg-[#F4F7F7]" />
            <div className="space-y-2">
              <div className="h-3.5 w-40 rounded bg-[#F0F0F0]" />
              <div className="h-3 w-64 max-w-full rounded bg-[#F4F7F7]" />
            </div>
          </div>
          <div className="h-24 rounded-xl border border-[#F0F0F0] bg-[#FBFBFB]" />
          <div className="grid gap-3 sm:grid-cols-3">
            {[0, 1, 2].map((index) => (
              <div key={index} className="h-9 rounded-lg bg-[#F4F7F7]" />
            ))}
          </div>
        </div>
      )}

      {/* Warm Light-Orange Empty State */}
      {!isRunning && !response && !error && !(isChecking && !isConnected) && (
        <div className="rounded-2xl border border-[#E5E5E5] bg-gradient-to-br from-[#FFF5EB] via-[#FDF9F3] to-[#F4F7F7] px-6 py-12 text-center">
          {!isConnected ? (
            <>
              <span className="mx-auto inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#E5E5E5] bg-white text-[#F59E0B]">
                <Database className="h-5 w-5" strokeWidth={1.75} />
              </span>
              <h2 className="type-card-title mt-4">Connect a PostgreSQL Database</h2>
              <p className="mx-auto mt-2 max-w-md text-[15px] leading-[1.6] text-[#646567]">
                Attach your PostgreSQL or Supabase URI to inspect live schemas and run
                AST-guarded natural-language queries.
              </p>
              <button
                type="button"
                onClick={openConnectModal}
                className="btn-prisma-primary mt-5 inline-flex items-center gap-2 rounded-full px-6 py-2.5 text-[14px] shadow-[0_8px_22px_-6px_rgba(245,158,11,0.32),0_2px_6px_rgba(0,0,0,0.14)]"
              >
                <Database className="h-4 w-4" strokeWidth={1.75} />
                <span>Connect Database</span>
              </button>
            </>
          ) : (
            <>
              <span className="mx-auto inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#E5E5E5] bg-white text-[#00BBCB]">
                <Sparkles className="h-5 w-5" strokeWidth={1.75} />
              </span>
              <h2 className="type-card-title mt-4">Ready for Natural-Language SQL</h2>
              <p className="mx-auto mt-2 max-w-md text-[15px] leading-[1.6] text-[#646567]">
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
