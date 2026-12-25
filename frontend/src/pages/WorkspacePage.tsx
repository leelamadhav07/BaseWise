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
  Database,
  Loader2,
  Play,
  RotateCcw,
  ShieldAlert,
  Table2,
  TrendingUp,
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
 * Supports Markdown headings, paragraphs, bullet/numbered lists, fenced code,
 * inline code, and **bold** styling.
 */
function renderAnswerSummary(answer: string): ReactElement {
  const lines = answer.replace(/\r\n/g, "\n").split("\n");
  const nodes: ReactElement[] = [];
  let currentList: "ul" | "ol" | null = null;
  let listItems: ReactElement[] = [];
  let paragraphLines: string[] = [];
  let inCodeBlock = false;
  let codeLines: string[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    const paragraph = paragraphLines.join(" ");
    paragraphLines = [];
    nodes.push(
      <p key={nodes.length} className="text-[#151515] leading-relaxed mb-2">
        {renderInlineMarkdown(paragraph)}
      </p>,
    );
  };

  const flushList = () => {
    if (!currentList || listItems.length === 0) {
      currentList = null;
      listItems = [];
      return;
    }
    const ListTag = currentList;
    nodes.push(
      ListTag === "ul" ? (
        <ul key={nodes.length} className="list-disc pl-6 space-y-1.5 text-[#151515] leading-relaxed mt-1 mb-2">
          {listItems}
        </ul>
      ) : (
        <ol key={nodes.length} className="list-decimal pl-6 space-y-1.5 text-[#151515] leading-relaxed mt-1 mb-2">
          {listItems}
        </ol>
      ),
    );
    currentList = null;
    listItems = [];
  };

  const flushBlocks = () => {
    flushParagraph();
    flushList();
  };

  const TABLE_ROW_RE = /^\s*\|.*\|\s*$/;
  const TABLE_SEP_RE = /^\s*\|[\s\-:|]+\|\s*$/;

  for (let i = 0; i < lines.length; i += 1) {
    const rawLine = lines[i];
    const line = rawLine.trimEnd();
    const trimmed = line.trim();
    const fenceMatch = trimmed.match(/^```[\w-]*\s*$/);

    if (fenceMatch) {
      if (inCodeBlock) {
        const codeText = codeLines.join("\n");
        codeLines = [];
        inCodeBlock = false;
        nodes.push(
          <pre
            key={nodes.length}
            className="mt-2 mb-3 overflow-x-auto rounded-lg border border-[#2A2D37] bg-[#16181D] p-3.5 text-[12px] leading-relaxed text-[#E6E6E6]"
          >
            <code className="whitespace-pre font-mono">{codeText}</code>
          </pre>,
        );
      } else {
        flushBlocks();
        inCodeBlock = true;
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(rawLine);
      continue;
    }

    // GFM pipe table: header row followed by a separator row (|---|).
    if (
      TABLE_ROW_RE.test(trimmed) &&
      i + 1 < lines.length &&
      TABLE_SEP_RE.test(lines[i + 1].trim())
    ) {
      flushBlocks();
      const tableLines: string[] = [];
      let j = i;
      while (j < lines.length && TABLE_ROW_RE.test(lines[j].trim())) {
        tableLines.push(lines[j].trim());
        j += 1;
      }
      i = j - 1;
      nodes.push(renderTable(tableLines, i));
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,6})\s+(.*)$/);
    if (headingMatch) {
      flushBlocks();
      const level = headingMatch[1].length;
      const content = renderInlineMarkdown(headingMatch[2].trim());
      if (level <= 2) {
        nodes.push(
          <h2 key={nodes.length} className="mt-4 mb-2 text-[15px] font-semibold text-[#111111] first:mt-0">
            {content}
          </h2>,
        );
      } else if (level === 3) {
        nodes.push(
          <h3 key={nodes.length} className="mt-4 mb-1.5 text-[14px] font-semibold text-[#111111] first:mt-0">
            {content}
          </h3>,
        );
      } else {
        nodes.push(
          <h4 key={nodes.length} className="mt-3 mb-1.5 text-[13px] font-semibold text-[#111111] first:mt-0">
            {content}
          </h4>,
        );
      }
      continue;
    }

    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushBlocks();
      nodes.push(<hr key={nodes.length} className="my-3 border-[#E5E5E5]" />);
      continue;
    }

    const bulletMatch = trimmed.match(/^[-*+]\s+(.*)$/);
    const numberMatch = trimmed.match(/^\d+[.)]\s+(.*)$/);
    if (bulletMatch || numberMatch) {
      flushParagraph();
      const nextList: "ul" | "ol" = bulletMatch ? "ul" : "ol";
      if (currentList && currentList !== nextList) flushList();
      currentList = nextList;
      const content = (bulletMatch?.[1] ?? numberMatch?.[1] ?? "").trim();
      listItems.push(
        <li key={`${nodes.length}-${listItems.length}`} className="mb-1">
          {renderInlineMarkdown(content)}
        </li>,
      );
      continue;
    }

    const quoteMatch = trimmed.match(/^>\s?(.*)$/);
    if (quoteMatch) {
      flushBlocks();
      nodes.push(
        <blockquote
          key={nodes.length}
          className="border-l-2 border-[#00BBCB] bg-[#F8F9FA] px-3 py-2 text-[13px] text-[#3A3B3C] leading-relaxed"
        >
          {renderInlineMarkdown(quoteMatch[1].trim())}
        </blockquote>,
      );
      continue;
    }

    if (trimmed.length === 0) {
      flushBlocks();
      continue;
    }

    flushList();
    paragraphLines.push(trimmed);
  }

  if (inCodeBlock && codeLines.length > 0) {
    nodes.push(
      <pre
        key={nodes.length}
        className="mt-2 mb-3 overflow-x-auto rounded-lg border border-[#2A2D37] bg-[#16181D] p-3.5 text-[12px] leading-relaxed text-[#E6E6E6]"
      >
        <code className="whitespace-pre font-mono">{codeLines.join("\n")}</code>
      </pre>,
    );
  }
  flushBlocks();

  return <div className="space-y-3">{nodes}</div>;
}

/**
 * Render inline Markdown (`code` and **bold**) safely without dangerouslySetInnerHTML.
 */
function renderInlineMarkdown(text: string): (string | ReactElement)[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  const nodes: (string | ReactElement)[] = [];
  parts.forEach((part, idx) => {
    if (!part) return;
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      nodes.push(
        <code
          key={idx}
          className="rounded border border-[#E5E5E5] bg-[#F4F7F7] px-1 py-0.5 font-mono text-[12px] text-[#111111]"
        >
          {part.slice(1, -1)}
        </code>,
      );
    } else if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
      nodes.push(
        <strong key={idx} className="font-semibold">
          {part.slice(2, -2)}
        </strong>,
      );
    } else {
      nodes.push(part);
    }
  });
  return nodes;
}

/**
 * Render a GFM pipe table as a bordered, scrollable HTML table.
 * Preserves cell alignment and inline Markdown (code / bold).
 */
function renderTable(tableLines: string[], keyIndex: number): ReactElement {
  const rows = tableLines.map((line) => {
    const cleaned = line.replace(/^\s*\|/, "").replace(/\|\s*$/, "");
    return cleaned.split("|").map((cell) => cell.trim());
  });

  const header = rows[0] || [];
  const dataRows = rows.slice(2); // skip the separator row (index 1)

  return (
    <div
      key={keyIndex}
      className="overflow-x-auto mt-2 mb-3 border border-[#E5E5E5] rounded-lg"
    >
      <table className="border-collapse text-[#151515] text-[12px] leading-relaxed w-full min-w-[260px]">
        <thead>
          <tr className="border-b border-[#E5E5E5] bg-[#F8F9FA]">
            {header.map((cell, idx) => (
              <th
                key={idx}
                className="border border-[#E5E5E5] px-2 py-1 text-left font-semibold text-[11px] text-[#666666]"
              >
                {renderInlineMarkdown(cell)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dataRows.map((row, ridx) => (
            <tr key={ridx} className="border-b border-[#E5E5E5] bg-white">
              {row.map((cell, cidx) => (
                <td
                  key={cidx}
                  className="border border-[#E5E5E5] px-2 py-1 text-[12px] text-[#151515]"
                >
                  {renderInlineMarkdown(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function isAnswerOnlyResponse(response: QueryResponse): boolean {
  return (
    response.status === "advisory" ||
    response.status === "conversational" ||
    response.status === "off_topic" ||
    response.route === "architecture_advisory" ||
    response.route === "conversational" ||
    response.route === "off_topic" ||
    (!response.sql && !response.result && Boolean(response.answer))
  );
}

const STRICT_INTERNAL_TABLES = new Set(["refresh_tokens", "query_history", "oauth_accounts"]);

function isInternalAppTable(
  tableName: string,
  info: { columns?: Array<{ name: string }> } | undefined,
): boolean {
  const lowered = tableName.toLowerCase();
  if (STRICT_INTERNAL_TABLES.has(lowered)) return true;
  if (lowered === "users") {
    return Boolean(
      info?.columns?.some((column) => column.name.toLowerCase() === "hashed_password"),
    );
  }
  return false;
}

function isExecutedDdl(response: QueryResponse): boolean {
  const sql = response.sql ?? "";
  return (
    Boolean(response.result) &&
    response.requires_confirmation === false &&
    /^(?:CREATE|ALTER|DROP|RENAME)\b/i.test(sql.trim())
  );
}

export function WorkspacePage() {
  const { pendingInsert, clearPendingInsert, openConnectModal, refreshWorkspaceSchema } =
    useOutletContext<WorkbenchOutletContext>();
  const {
    isConnected,
    isChecking,
    schema,
    refreshStatus,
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
        setResultsView(state.rerunResponse.chart_spec ? "chart" : "table");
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
    const tableEntries = schema?.tables
      ? Object.entries(schema.tables).filter(
          ([tableName, info]) => !isInternalAppTable(tableName, info),
        )
      : [];
    const tableNames = tableEntries.map(([tableName]) => tableName);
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
    } else if (tableNames[0]) {
      chips.push(`What columns does ${tableNames[0]} have?`);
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
        setResultsView(res.chart_spec ? "chart" : "table");
        if (isExecutedDdl(res)) {
          void refreshWorkspaceSchema?.();
        }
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
      setResultsView(confirmed.chart_spec ? "chart" : "table");
      if (isExecutedDdl(confirmed)) {
        void refreshWorkspaceSchema?.();
      }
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
      {/* Clean Workspace Header (connection lives solely in top bar) */}
      <div>
        <h1 className="text-[20px] font-medium tracking-[-0.025em] text-[#111111]">
          SQL Workbench
        </h1>
        <p className="mt-0.5 text-[14px] text-[#666666]">
          Ask a question about your schema to generate validated PostgreSQL.
        </p>
      </div>

      {/* Flat Hairline Query Composer */}
      <form
        onSubmit={handleFormSubmit}
        className="overflow-hidden rounded-lg border border-[#E5E5E5] bg-white"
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
            placeholder={
              isConnected
                ? "Ask in plain English, e.g. top 10 customers by order total"
                : "Connect a database to run queries"
            }
            className="min-h-[84px] w-full resize-none border-0 bg-transparent text-[15px] leading-[1.6] text-[#111111] placeholder:text-[#9CA3AF] focus:outline-none"
          />

          {/* Dynamic Starter Chips */}
          {isConnected && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              {starterChips.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => {
                    setQuestion(chip);
                    textareaRef.current?.focus();
                  }}
                  className="rounded-md border border-[#E5E5E5] bg-[#F8F9FA] px-2.5 py-1 text-[12px] text-[#555555] transition-colors hover:border-[#D4D4D8] hover:text-[#111111]"
                >
                  {chip}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E5E5] bg-[#F8F9FA] px-4 py-2.5">
          {/* Multi-Turn Context Switch */}
          <button
            type="button"
            role="switch"
            aria-checked={useContext}
            disabled={!isConnected}
            onClick={() => setUseContext((prev) => !prev)}
            className="inline-flex items-center gap-2 rounded-md py-0.5 pr-1 text-[12px] font-medium text-[#666666] hover:text-[#111111] disabled:opacity-50"
          >
            <span
              className={`relative inline-flex h-4 w-7 shrink-0 items-center rounded-full transition-colors ${
                useContext ? "bg-[#111111]" : "bg-[#D4D4D8]"
              }`}
            >
              <span
                className={`inline-block h-3 w-3 rounded-full bg-white transition-transform ${
                  useContext ? "translate-x-3.5" : "translate-x-0.5"
                }`}
              />
            </span>
            <span>Follow-up context</span>
          </button>

          <div className="flex items-center gap-2.5">
            <span className="hidden rounded border border-[#E5E5E5] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#666666] sm:inline-block">
              ⌘ Enter
            </span>

            <button
              type="submit"
              disabled={!isConnected || !question.trim() || isRunning || isConfirming}
              title={!isConnected ? "Connect a database first." : undefined}
              className="btn-prisma-primary inline-flex items-center gap-1.5 rounded-md px-4 py-1.5 text-[13px]"
            >
              {isRunning ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                  <span>Running…</span>
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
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
              {/* Blocked or Execution-Error Notice (hidden for answer-only advisory/chat responses) */}
              {(!response.safe ||
                (!isAnswerOnlyResponse(response) && !response.result && Boolean(response.message))) && (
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

              {/* Answer Summary Box (Flat Hairline Surface) */}
              {(response.answer || response.llm_provider || response.retries_used > 0) && (
                <div className="rounded-lg border border-[#E5E5E5] bg-white p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5E5] pb-2.5">
                    <span className="text-[12px] font-medium text-[#666666]">
                      Answer
                    </span>

                    <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-[#666666] tabular-nums">
                      {response.llm_provider && (
                        <span>
                          {formatProviderName(response.llm_provider)}
                          {response.llm_model ? ` · ${response.llm_model}` : ""}
                        </span>
                      )}
                      {response.retries_used > 0 && (
                        <span className="inline-flex items-center gap-1 rounded border border-[#E5E5E5] bg-[#F8F9FA] px-2 py-0.5 text-[#111111]">
                          <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
                          <span>
                            {response.retries_used}{" "}
                            {response.retries_used === 1 ? "retry" : "retries"}
                          </span>
                        </span>
                      )}
                      {response.result?.execution_time_ms !== undefined &&
                        response.result?.execution_time_ms !== null && (
                          <span className="rounded border border-[#E5E5E5] bg-[#F8F9FA] px-2 py-0.5">
                            {response.result.execution_time_ms.toFixed(1)} ms
                          </span>
                        )}
                    </div>
                  </div>

                  {response.answer ? (
                    <div className="mt-3 text-[14px]">
                      {renderAnswerSummary(response.answer)}
                    </div>
                  ) : (
                    <p className="mt-3 text-[13px] text-[#666666]">
                      Summary unavailable. See the SQL and results below.
                    </p>
                  )}
                  {response.identifier_corrections && response.identifier_corrections.length > 0 && (
                    <div className="mt-3 pt-2 border-t border-[#E5E5E5]">
                      <p className="text-[11px] text-[#666666] leading-relaxed">
                        <span className="font-semibold text-[#111111]">Auto-corrected:</span>{" "}
                        {response.identifier_corrections.map(
                          (c: { original: string; corrected: string; type: string }, idx: number) => (
                          <span key={idx} className="text-[#111111]">
                            {idx > 0 && "; "}
                            `{c.original}` → `{c.corrected}`
                          </span>
                        ))}
                        .
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* Generated SQL Viewer (hidden for conversational / empty SQL responses) */}
              {response.sql && response.sql.trim() && (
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

              {/* Results View Toggle + Chart / Table (hidden when empty) */}
              {response.result &&
                (response.result.rows.length > 0 ||
                  response.result.columns.length > 0 ||
                  response.result.rows_affected != null) && (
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

      {/* Minimal Flat Empty State */}
      {!isRunning && !response && !error && !(isChecking && !isConnected) && (
        <div className="rounded-lg border border-dashed border-[#D4D4D8] bg-white px-6 py-12 text-center">
          {!isConnected ? (
            <>
              <Database className="mx-auto h-5 w-5 text-[#666666]" strokeWidth={1.5} />
              <h2 className="mt-3 text-[15px] font-medium tracking-[-0.02em] text-[#111111]">
                No database connected
              </h2>
              <p className="mx-auto mt-1 max-w-sm text-[13px] text-[#666666]">
                Connect via Supabase OAuth or a PostgreSQL connection string to inspect tables and run queries.
              </p>
              <button
                type="button"
                onClick={openConnectModal}
                className="btn-prisma-primary mt-4 inline-flex items-center gap-1.5 rounded-md px-4 py-2 text-[13px]"
              >
                <Database className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Connect database</span>
              </button>
            </>
          ) : (
            <p className="text-[13px] text-[#666666]">
              Pick a prompt above or select a table from the schema inspector.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
