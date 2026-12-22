import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeftRight,
  ArrowRight,
  Check,
  ChevronDown,
  Cpu,
  RotateCcw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { BranchingArchitectureSection } from "../components/BranchingArchitectureSection";
import { Footer } from "../components/Footer";
import { Navbar } from "../components/Navbar";
import { SqlCodeViewer } from "../components/SqlCodeViewer";
import { useAuth } from "../context/AuthContext";
import { useScrollReveal } from "../hooks/useScrollReveal";

type ShowcaseTabId = "analytics" | "dryrun" | "failover";

interface ShowcaseTab {
  id: ShowcaseTabId;
  label: string;
  question: string;
  providerLabel: string;
  retryBadge?: string;
  sql: string;
  safe: boolean;
  riskScore: number;
  riskLevel: "low" | "medium";
  note: string;
  columns?: string[];
  rows?: Array<Array<string | number>>;
  dryRunMeta?: {
    estimatedRows: number;
    reasons: string[];
  };
}

const SHOWCASE_TABS: ShowcaseTab[] = [
  {
    id: "analytics",
    label: "Analytics Query",
    question: "Show active order count and total revenue grouped by customer tier",
    providerLabel: "Groq · llama-3.3-70b-versatile",
    sql: `SELECT
  c.tier,
  COUNT(o.id) AS active_orders,
  ROUND(SUM(o.total_amount), 2) AS total_revenue
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status = 'completed'
GROUP BY c.tier
ORDER BY total_revenue DESC;`,
    safe: true,
    riskScore: 5,
    riskLevel: "low",
    note: "Read-only SELECT validated by SQLGlot AST parser before reaching PostgreSQL.",
    columns: ["tier", "active_orders", "total_revenue"],
    rows: [
      ["enterprise", 142, "48920.50"],
      ["growth", 89, "16410.00"],
      ["starter", 34, "3190.25"],
    ],
  },
  {
    id: "dryrun",
    label: "Guarded UPDATE Dry-Run",
    question: "Archive pending orders created before 2024 for customer 42",
    providerLabel: "Groq · llama-3.3-70b-versatile",
    sql: `UPDATE orders
SET status = 'archived'
WHERE customer_id = 42
  AND status = 'pending'
  AND created_at < '2024-01-01';`,
    safe: true,
    riskScore: 52,
    riskLevel: "medium",
    note: "Executed inside an isolated BEGIN ... ROLLBACK dry-run. Zero rows committed without confirmation token.",
    dryRunMeta: {
      estimatedRows: 3,
      reasons: [
        "Scoped UPDATE statement with explicit WHERE clause",
        "Requires human-in-the-loop approval before commit",
      ],
    },
  },
  {
    id: "failover",
    label: "Groq → Gemini Auto-Failover",
    question: "Count distinct products ordered during the last quarter",
    providerLabel: "Gemini · gemini-2.5-flash",
    retryBadge: "Self-corrected (1 retry)",
    sql: `SELECT COUNT(DISTINCT oi.product_id) AS count
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE o.created_at >= NOW() - INTERVAL '90 days';`,
    safe: true,
    riskScore: 5,
    riskLevel: "low",
    note: "Primary Groq rate limit triggered circuit-breaker cooldown; Gemini completed generation and self-corrected column scope.",
    columns: ["count"],
    rows: [[6]],
  },
];

const FAQ_ITEMS = [
  {
    question: "How do I connect Supabase or cloud PostgreSQL over IPv4 networks?",
    answer:
      "Paste your Supabase Transaction or Session Pooler PostgreSQL URI directly inside the workspace Connect Database modal. BaseWise automatically percent-encodes reserved characters (like @ or !) inside passwords and keeps your connection strictly scoped to your active session.",
  },
  {
    question: "Can BaseWise accidentally delete or overwrite production rows?",
    answer:
      "No. BaseWise blocks all DDL statements (DROP, ALTER, TRUNCATE, CREATE), multi-statement payloads, SQL comments, and unscoped UPDATE/DELETE queries at the SQLGlot AST layer. Scoped mutations always execute inside a rolled-back dry-run first and require an explicit confirmation token to commit.",
  },
  {
    question: "What happens if Groq reaches rate limits or token quotas?",
    answer:
      "When Groq returns a rate-limit or capacity error, LLMService triggers a timed cooldown circuit breaker and fails over seamlessly to Google Gemini across SQL generation, SQL self-correction, and answer summarization, reporting the active provider and model in the workspace.",
  },
  {
    question: "Are my database credentials or query history shared with other accounts?",
    answer:
      "Never. DatabaseManager stores connections and schema caches strictly per authenticated user_id with no silent .env fallback. Signing out or disconnecting tears down your live connection immediately, and query history rows are isolated per user_id in SQLite.",
  },
  {
    question: "How does BaseWise protect exported CSV files in Excel?",
    answer:
      "All CSV exports sanitize cell values starting with spreadsheet formula characters (=, +, -, @, tab, or carriage return) following OWASP CSV injection guidance while keeping raw JSON exports structured and clean.",
  },
];

function RevealBlock({
  children,
  className = "",
  delayMs = 0,
}: {
  children: ReactNode;
  className?: string;
  delayMs?: number;
}) {
  const { ref, isVisible } = useScrollReveal<HTMLDivElement>();
  return (
    <div
      ref={ref}
      data-visible={isVisible ? "true" : "false"}
      style={delayMs > 0 ? { transitionDelay: `${delayMs}ms` } : undefined}
      className={`scroll-reveal ${className}`}
    >
      {children}
    </div>
  );
}

export function LandingPage() {
  const { isAuthenticated } = useAuth();
  const [activeTabId, setActiveTabId] = useState<ShowcaseTabId>("analytics");
  const [openFaqIdx, setOpenFaqIdx] = useState<number | null>(0);

  const activeTab =
    SHOWCASE_TABS.find((tab) => tab.id === activeTabId) ?? SHOWCASE_TABS[0];

  const scrollToSection = (sectionId: string) => {
    const el = document.getElementById(sectionId);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  return (
    <div className="min-h-screen bg-white text-[#3A3B3C]">
      {/* Floating Centered Pill Navbar */}
      <Navbar onSectionClick={scrollToSection} />

      <main>
        {/* Prisma-Style Editorial Hero with Subtle Pastel Prism Washes */}
        <section className="relative overflow-hidden border-b border-[#E5E5E5] bg-white pt-16 pb-20">
          <div
            className="pointer-events-none absolute inset-x-0 top-0 h-[520px]"
            style={{
              background:
                "radial-gradient(circle at 26% 24%, rgba(0, 187, 203, 0.08), transparent 42%), radial-gradient(circle at 55% 18%, rgba(245, 158, 11, 0.08), transparent 42%), radial-gradient(circle at 76% 28%, rgba(251, 113, 133, 0.08), transparent 42%)",
            }}
            aria-hidden="true"
          />

          <div className="relative mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="mx-auto max-w-3xl text-center">
              <h1 className="type-display-hero">
                Natural-language SQL, from prompt to production
              </h1>

              <p className="mx-auto mt-6 max-w-2xl text-[18px] leading-[1.6] text-[#646567]">
                Give your team a schema-aware PostgreSQL workbench with SQLGlot AST risk
                scoring, transactional dry-run approvals, and automatic Groq-to-Gemini failover.
              </p>

              {/* 3 Horizontal Colored Checkmark Highlights */}
              <div className="mt-7 flex flex-wrap items-center justify-center gap-x-7 gap-y-2.5 text-[14px] font-medium text-[#3A3B3C]">
                <span className="inline-flex items-center gap-1.5">
                  <Check className="h-4 w-4 text-[#00BBCB]" strokeWidth={2.25} />
                  <span>AST-validated queries</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Check className="h-4 w-4 text-[#F59E0B]" strokeWidth={2.25} />
                  <span>Transactional dry-run gates</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Check className="h-4 w-4 text-[#FB7185]" strokeWidth={2.25} />
                  <span>Groq → Gemini failover</span>
                </span>
              </div>

              {/* Pill CTAs */}
              <div className="mt-8 flex flex-wrap items-center justify-center gap-3.5">
                <Link
                  to={isAuthenticated ? "/workspace" : "/register"}
                  className="inline-flex items-center rounded-full bg-[#151515] px-7 py-3 text-[15px] font-medium text-[#F9FAF5] shadow-[0_8px_22px_-6px_rgba(245,158,11,0.35),0_2px_6px_rgba(0,0,0,0.16)] transition hover:bg-[#2A2B2D] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                >
                  Launch Workbench
                </Link>

                <button
                  type="button"
                  onClick={() => scrollToSection("architecture")}
                  className="inline-flex items-center rounded-full border border-[#DBDBDB] bg-white px-7 py-3 text-[15px] font-medium text-[#151515] transition hover:border-[#F59E0B]/60 hover:bg-[#F5F5F5] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                >
                  Explore Architecture
                </button>
              </div>
            </div>

            {/* Interactive Live Workbench Preview Framed in Soft Prism Wash */}
            <div className="mx-auto mt-14 max-w-5xl">
              <div className="rounded-2xl border border-[#E5E5E5] bg-gradient-to-br from-[#F4F7F7] via-white to-[#FDF6F0] p-2.5 sm:p-3">
                <div className="surface-hairline overflow-hidden rounded-xl">
                  {/* Window Header + Scenario Tabs */}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E5E5E5] bg-[#F5F5F5] px-4 pt-2.5">
                    <div
                      className="flex flex-wrap items-center gap-1"
                      role="tablist"
                      aria-label="Live workflow preview modes"
                    >
                      {SHOWCASE_TABS.map((tab) => {
                        const active = tab.id === activeTab.id;
                        return (
                          <button
                            key={tab.id}
                            type="button"
                            role="tab"
                            aria-selected={active}
                            onClick={() => setActiveTabId(tab.id)}
                            className={`border-b-2 px-3.5 pt-1 pb-2.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 ${
                              active
                                ? "border-[#00BBCB] text-[#151515]"
                                : "border-transparent text-[#646567] hover:text-[#151515]"
                            }`}
                          >
                            {tab.label}
                          </button>
                        );
                      })}
                    </div>

                    <span className="pb-2 font-mono text-[12px] text-[#646567]">
                      console.basewise.app
                    </span>
                  </div>

                  {/* Window Body */}
                  <div className="space-y-4 bg-white p-5 sm:p-6">
                    {/* Prompt + Telemetry */}
                    <div className="surface-soft flex flex-wrap items-center justify-between gap-3 rounded-lg px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <Sparkles className="h-4 w-4 shrink-0 text-[#00BBCB]" strokeWidth={1.75} />
                        <span className="text-[15px] font-medium text-[#151515]">
                          {activeTab.question}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 font-mono text-[12px] tabular-nums">
                        <span className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-medium text-[#3A3B3C]">
                          <Cpu className="h-3 w-3 text-[#00BBCB]" strokeWidth={1.75} />
                          <span>{activeTab.providerLabel}</span>
                        </span>
                        {activeTab.retryBadge && (
                          <span className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-medium text-[#151515]">
                            <RotateCcw className="h-3 w-3 text-[#F59E0B]" strokeWidth={1.75} />
                            <span>{activeTab.retryBadge}</span>
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Generated SQL */}
                    <SqlCodeViewer
                      sql={activeTab.sql}
                      safe={activeTab.safe}
                      riskScore={activeTab.riskScore}
                      riskLevel={activeTab.riskLevel}
                      label="AST-Inspected PostgreSQL"
                    />

                    {/* Result or Dry-Run Preview */}
                    {activeTab.dryRunMeta ? (
                      <div className="rounded-lg border border-amber-300 bg-amber-50/70 p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-[14px] font-semibold text-[#151515]">
                            <ShieldAlert className="h-4 w-4 text-amber-600" strokeWidth={1.75} />
                            <span>Mutation Approval Required (Dry-Run Rolled Back)</span>
                          </div>
                          <span className="rounded border border-[#DBDBDB] bg-white px-2.5 py-0.5 font-mono text-[12px] font-medium text-[#151515] tabular-nums">
                            Est. {activeTab.dryRunMeta.estimatedRows} rows affected
                          </span>
                        </div>
                        <ul className="mt-2.5 list-disc space-y-1 pl-6 text-[14px] text-[#3A3B3C]">
                          {activeTab.dryRunMeta.reasons.map((reason) => (
                            <li key={reason}>{reason}</li>
                          ))}
                        </ul>
                        <p className="mt-2.5 text-[13px] text-[#646567]">{activeTab.note}</p>
                      </div>
                    ) : (
                      activeTab.columns &&
                      activeTab.rows && (
                        <div className="surface-hairline overflow-hidden rounded-lg">
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5E5] bg-[#FBFBFB] px-4 py-2.5 text-[13px] text-[#646567]">
                            <span>{activeTab.note}</span>
                            <span className="rounded border border-[#E5E5E5] bg-white px-2 py-0.5 font-mono text-[12px] text-[#151515] tabular-nums">
                              {activeTab.rows.length}{" "}
                              {activeTab.rows.length === 1 ? "row" : "rows"}
                            </span>
                          </div>
                          <div className="overflow-x-auto">
                            <table
                              className={`${
                                activeTab.columns.length <= 2 ? "min-w-[260px]" : "min-w-full"
                              } border-collapse text-left text-[13px]`}
                            >
                              <thead className="border-b border-[#E5E5E5] bg-[#FBFBFB]">
                                <tr>
                                  <th className="w-10 border-r border-[#F0F0F0] px-3 py-2 text-right font-mono text-[12px] font-medium text-[#646567]">
                                    #
                                  </th>
                                  {activeTab.columns.map((col, idx) => {
                                    const isMultiNum =
                                      activeTab.columns &&
                                      activeTab.columns.length > 1 &&
                                      idx > 0;
                                    return (
                                      <th
                                        key={col}
                                        className={`border-r border-[#F0F0F0] px-3.5 py-2 font-mono text-[12px] font-medium text-[#151515] last:border-r-0 ${
                                          isMultiNum ? "text-right" : "text-left"
                                        }`}
                                      >
                                        {col}
                                      </th>
                                    );
                                  })}
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-[#F0F0F0] bg-white">
                                {activeTab.rows.map((row, rowIdx) => (
                                  <tr key={rowIdx} className="hover:bg-[#FBFBFB]">
                                    <td className="border-r border-[#F0F0F0] bg-[#FBFBFB] px-3 py-2.5 text-right font-mono text-[12px] text-[#646567] tabular-nums">
                                      {rowIdx + 1}
                                    </td>
                                    {row.map((cell, cellIdx) => {
                                      const isMultiNum =
                                        activeTab.columns &&
                                        activeTab.columns.length > 1 &&
                                        cellIdx > 0;
                                      return (
                                        <td
                                          key={cellIdx}
                                          className={`border-r border-[#F0F0F0] px-3.5 py-2.5 font-mono text-[13px] text-[#151515] tabular-nums last:border-r-0 ${
                                            isMultiNum ? "text-right" : "text-left"
                                          }`}
                                        >
                                          {cell}
                                        </td>
                                      );
                                    })}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Prisma Alternating Split Cards + Central Contract Connector */}
        <section
          id="capabilities"
          className="scroll-mt-24 border-b border-[#E5E5E5] bg-[#FAFAFA] py-20"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            {/* Split Card 1: AST Guardrails */}
            <RevealBlock>
              <div className="surface-hairline grid overflow-hidden rounded-2xl lg:grid-cols-2">
                <div className="flex flex-col justify-center p-8 sm:p-10">
                  <div className="inline-flex items-center gap-2 text-[13px] font-medium text-[#3A3B3C]">
                    <span className="h-2 w-2 rounded-full bg-[#00BBCB]" />
                    <span>Deterministic data layer</span>
                  </div>
                  <h2 className="font-display mt-3 text-[28px] leading-[1.2] font-medium tracking-[-0.02em] text-[#151515]">
                    SQLGlot AST Guard
                  </h2>
                  <p className="mt-3 text-[15px] leading-[1.6] text-[#646567]">
                    Every generated SQL statement is parsed into an abstract syntax tree and
                    scored 0–100 before touching your database.
                  </p>

                  <ul className="mt-5 space-y-2 text-[14px] text-[#3A3B3C]">
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Blocks DDL (DROP, ALTER, TRUNCATE), comments, and stacked queries</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Rejects unscoped or tautological UPDATE / DELETE mutations</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Multi-turn context across your last 3 user-scoped queries</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>OWASP-sanitized CSV &amp; structured JSON exports from History</span>
                    </li>
                  </ul>

                  <button
                    type="button"
                    onClick={() => scrollToSection("architecture")}
                    className="mt-6 inline-flex items-center gap-1.5 text-[14px] font-medium text-[#151515] hover:text-[#646567] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                  >
                    <span>Explore execution flow</span>
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </button>
                </div>

                <div className="flex items-center justify-center bg-gradient-to-br from-[#F4F7F7] via-[#FDF8F2] to-[#FCEFF0] p-6 sm:p-10">
                  <div className="surface-hairline w-full max-w-md overflow-hidden rounded-xl">
                    <div className="flex items-center gap-1.5 border-b border-[#F0F0F0] bg-[#FBFBFB] px-4 py-2.5">
                      <span className="h-2 w-2 rounded-full bg-[#E5E5E5]" />
                      <span className="h-2 w-2 rounded-full bg-[#E5E5E5]" />
                      <span className="h-2 w-2 rounded-full bg-[#E5E5E5]" />
                      <span className="ml-2 font-mono text-[11px] text-[#646567]">
                        sql_safety_service.py
                      </span>
                    </div>
                    <pre className="p-4 font-mono text-[12px] leading-6 text-[#151515]">
                      <code>{`assessment = sql_safety.assess_risk(sql)
# {
#   "safe": True,
#   "operation": "SELECT",
#   "risk_score": 5,
#   "risk_level": "low",
#   "requires_confirmation": False
# }`}</code>
                    </pre>
                  </div>
                </div>
              </div>
            </RevealBlock>

            {/* Center Connector Badge (Screenshot 3 style) */}
            <div className="flex flex-col items-center py-4">
              <div className="h-6 w-px bg-[#E5E5E5]" />
              <div className="inline-flex items-center gap-2 rounded-lg border border-[#E5E5E5] bg-white px-3.5 py-1.5 font-mono text-[12px] text-[#151515]">
                <ArrowLeftRight className="h-3.5 w-3.5 text-[#00BBCB]" strokeWidth={1.75} />
                <span>contract.sqlglot</span>
              </div>
              <span className="mt-1.5 text-[12px] italic text-[#646567]">
                The shared guardrail across your stack
              </span>
              <div className="h-6 w-px bg-[#E5E5E5]" />
            </div>

            {/* Split Card 2: Per-User Postgres & HITL Dry-Run */}
            <RevealBlock delayMs={60}>
              <div className="surface-hairline grid overflow-hidden rounded-2xl lg:grid-cols-2">
                <div className="order-2 flex items-center justify-center bg-gradient-to-br from-[#F4F7F7] via-[#FBFBFB] to-[#FDF5EA] p-6 sm:p-10 lg:order-1">
                  <div className="surface-hairline w-full max-w-md overflow-hidden rounded-xl">
                    <div className="flex items-center justify-between border-b border-[#F0F0F0] bg-[#FBFBFB] px-4 py-2.5 font-mono text-[11px]">
                      <span className="text-[#646567]">BASEWISE POSTGRES · SESSION POOLER</span>
                      <span className="inline-flex items-center gap-1.5 text-[#151515]">
                        <span className="h-1.5 w-1.5 rounded-full bg-[#00BBCB]" />
                        LIVE
                      </span>
                    </div>
                    <div className="space-y-3 p-4 font-mono text-[12px]">
                      <div className="flex items-center justify-between rounded border border-[#F0F0F0] bg-[#FBFBFB] px-3 py-2">
                        <span className="text-[#646567]">user_id isolation</span>
                        <span className="font-medium text-[#151515]">enforced</span>
                      </div>
                      <div className="flex items-center justify-between rounded border border-[#F0F0F0] bg-[#FBFBFB] px-3 py-2">
                        <span className="text-[#646567]">dry_run transaction</span>
                        <span className="font-medium text-amber-700">ROLLBACK (3 rows)</span>
                      </div>
                      <div className="flex items-center justify-between rounded border border-[#F0F0F0] bg-[#FBFBFB] px-3 py-2">
                        <span className="text-[#646567]">llm failover</span>
                        <span className="font-medium text-[#151515]">Groq → Gemini</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="order-1 flex flex-col justify-center p-8 sm:p-10 lg:order-2">
                  <div className="inline-flex items-center gap-2 text-[13px] font-medium text-[#3A3B3C]">
                    <span className="h-2 w-2 rounded-full bg-[#F59E0B]" />
                    <span>Isolated database runtime</span>
                  </div>
                  <h2 className="font-display mt-3 text-[28px] leading-[1.2] font-medium tracking-[-0.02em] text-[#151515]">
                    Per-User Postgres &amp; Dry-Run Gate
                  </h2>
                  <p className="mt-3 text-[15px] leading-[1.6] text-[#646567]">
                    Each authenticated user maintains an isolated PostgreSQL connection and
                    300s TTL schema cache—never falling back to shared server credentials.
                  </p>

                  <ul className="mt-5 space-y-2 text-[14px] text-[#3A3B3C]">
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Strict HTTP 400 gating on /query, /rerun, and /schema when disconnected</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Transactional dry-run rollback before committing UPDATE or DELETE</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Automatic connection teardown on sign-out and disconnect</span>
                    </li>
                    <li className="flex items-start gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#646567]" />
                      <span>Argon2id auth + rotating refresh tokens in WAL-mode SQLite</span>
                    </li>
                  </ul>

                  <Link
                    to={isAuthenticated ? "/workspace" : "/register"}
                    className="mt-6 inline-flex items-center gap-1.5 text-[14px] font-medium text-[#151515] hover:text-[#646567] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                  >
                    <span>Open SQL Workbench</span>
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </Link>
                </div>
              </div>
            </RevealBlock>
          </div>
        </section>

        {/* Neon-Inspired Interactive Branching Execution Architecture */}
        <div id="guardrails" className="scroll-mt-20">
          <BranchingArchitectureSection />
        </div>

        {/* Interactive FAQ Accordion */}
        <section id="faq" className="scroll-mt-24 bg-white py-20">
          <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8">
            <RevealBlock className="text-center">
              <div className="inline-flex items-center gap-2 text-[14px] font-medium text-[#3A3B3C]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#00BBCB]" />
                <span>Frequently asked questions</span>
              </div>
              <h2 className="type-section-heading mt-2.5">
                Technical clarity before you connect.
              </h2>
            </RevealBlock>

            <RevealBlock delayMs={50}>
              <div className="surface-hairline mt-12 divide-y divide-[#E5E5E5] overflow-hidden rounded-xl">
                {FAQ_ITEMS.map((item, idx) => {
                  const isOpen = openFaqIdx === idx;
                  return (
                    <div key={item.question}>
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => setOpenFaqIdx(isOpen ? null : idx)}
                        className="flex w-full items-center justify-between gap-4 px-6 py-5 text-left transition-colors hover:bg-[#FBFBFB] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#00BBCB]/30"
                      >
                        <span className="font-display text-[16px] font-medium text-[#151515]">
                          {item.question}
                        </span>
                        <ChevronDown
                          className={`h-4 w-4 shrink-0 text-[#646567] transition-transform duration-200 ${
                            isOpen ? "rotate-180 text-[#00BBCB]" : ""
                          }`}
                          strokeWidth={2}
                        />
                      </button>
                      <div className="accordion-panel" data-open={isOpen ? "true" : "false"}>
                        <div className="accordion-inner">
                          <p className="px-6 pb-5 text-[15px] leading-[1.6] text-[#3A3B3C]">
                            {item.answer}
                          </p>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </RevealBlock>
          </div>
        </section>

        {/* Bottom Pastel Prism CTA Banner (Screenshot 2) */}
        <section className="bg-white pb-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <RevealBlock>
              <div className="relative overflow-hidden rounded-2xl border border-[#E5E5E5] bg-gradient-to-br from-[#DCEEF1] via-[#FBF9F6] to-[#F7DCE0] px-6 py-16 text-center sm:px-12">
                <h2 className="type-section-heading mx-auto max-w-xl">
                  Ready to run natural-language SQL safely?
                </h2>
                <p className="mx-auto mt-4 max-w-lg text-[16px] leading-[1.6] text-[#3A3B3C]">
                  Connect your PostgreSQL or Supabase database in seconds—protected by
                  SQLGlot AST validation, transactional dry-runs, and per-user isolation.
                </p>

                <div className="mt-6 flex flex-wrap items-center justify-center gap-x-7 gap-y-2 text-[14px] font-medium text-[#3A3B3C]">
                  <span className="inline-flex items-center gap-1.5">
                    <Check className="h-4 w-4 text-[#00BBCB]" strokeWidth={2.25} />
                    <span>Zero blind mutations</span>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Check className="h-4 w-4 text-[#F59E0B]" strokeWidth={2.25} />
                    <span>Per-user connection isolation</span>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Check className="h-4 w-4 text-[#FB7185]" strokeWidth={2.25} />
                    <span>Groq + Gemini resilience</span>
                  </span>
                </div>

                <div className="mt-8 flex flex-wrap items-center justify-center gap-3.5">
                  <Link
                    to={isAuthenticated ? "/workspace" : "/register"}
                    className="inline-flex items-center rounded-full bg-[#151515] px-7 py-3 text-[15px] font-medium text-[#F9FAF5] shadow-[0_8px_22px_-6px_rgba(245,158,11,0.35),0_2px_6px_rgba(0,0,0,0.16)] transition hover:bg-[#2A2B2D] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                  >
                    {isAuthenticated ? "Open Workbench" : "Get started free"}
                  </Link>
                  <Link
                    to={isAuthenticated ? "/history" : "/login"}
                    className="inline-flex items-center rounded-full border border-[#DBDBDB] bg-white/80 px-7 py-3 text-[15px] font-medium text-[#151515] transition hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                  >
                    {isAuthenticated ? "View History" : "Log in"}
                  </Link>
                </div>
              </div>
            </RevealBlock>
          </div>
        </section>
      </main>

      <Footer onSectionClick={scrollToSection} />
    </div>
  );
}
