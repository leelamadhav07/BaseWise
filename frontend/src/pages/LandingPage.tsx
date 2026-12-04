import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  Cpu,
  Database,
  Download,
  GitBranch,
  Lock,
  Menu,
  MessageSquareCode,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  X,
} from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { Footer } from "../components/Footer";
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
    label: "Auto-Failover (Groq -> Gemini)",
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

const BENTO_CAPABILITIES = [
  {
    icon: ShieldCheck,
    title: "Deterministic AST Safety (SQLGlot)",
    description:
      "Every generated query is parsed into an abstract syntax tree, scored 0–100 for structural risk, and blocked if it contains DDL, comments, or multi-statement payloads.",
    tag: "AST Engine",
    accent: "from-sky-500/12 via-transparent to-transparent",
  },
  {
    icon: ShieldAlert,
    title: "Human-in-the-Loop Mutation Gate",
    description:
      "Scoped UPDATE and DELETE statements run inside a transactional dry-run rollback first, surfacing estimated_rows_affected before a user-bound confirmation token commits.",
    tag: "Dry-Run Rollback",
    accent: "from-amber-500/12 via-transparent to-transparent",
  },
  {
    icon: Cpu,
    title: "Dual-Engine Resilience (Groq + Gemini)",
    description:
      "Automatic circuit-breaker failover switches cleanly from Groq to Google Gemini on rate limits or transient outages, paired with execution-guided SQL self-correction.",
    tag: "Zero Single Point",
    accent: "from-emerald-500/12 via-transparent to-transparent",
  },
  {
    icon: Lock,
    title: "Per-User Isolated Sessions",
    description:
      "PostgreSQL connections and schema metadata caches are strictly keyed by authenticated user_id, backed by Argon2id password hashing and rotating refresh tokens.",
    tag: "Strict Isolation",
    accent: "from-sky-500/12 via-transparent to-transparent",
  },
  {
    icon: MessageSquareCode,
    title: "Multi-Turn Conversational Context",
    description:
      "Refine filters, sorting, and groupings naturally across your last 3 persisted queries without re-typing schemas or repeating table joins.",
    tag: "3-Turn Window",
    accent: "from-indigo-500/12 via-transparent to-transparent",
  },
  {
    icon: Download,
    title: "OWASP-Hardened CSV & JSON Exports",
    description:
      "Download audit-ready query outputs straight from Query History with formula-injection neutralization protecting spreadsheet users from leading =, +, -, or @ payloads.",
    tag: "Safe Export",
    accent: "from-slate-500/10 via-transparent to-transparent",
  },
];

const ARCHITECTURE_STEPS = [
  {
    step: "01",
    title: "TTL Schema Introspection",
    detail:
      "Inspects user-connected PostgreSQL tables, primary keys, and foreign keys into a thread-safe 300s per-user cache.",
  },
  {
    step: "02",
    title: "Off-Topic Gate & Dual LLM",
    detail:
      "Rejects conversational filler before execution; generates SQL via Groq with automatic Gemini failover and self-correction.",
  },
  {
    step: "03",
    title: "SQLGlot AST Risk Scorer",
    detail:
      "Parses AST structure to block DDL, stacked statements, comments, and unscoped mutations before opening a DB cursor.",
  },
  {
    step: "04",
    title: "Dry-Run / Scoped Execution",
    detail:
      "Read queries execute under statement timeouts; mutations dry-run via rollback and commit only on explicit user approval.",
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
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeTabId, setActiveTabId] = useState<ShowcaseTabId>("analytics");
  const [openFaqIdx, setOpenFaqIdx] = useState<number | null>(0);

  const activeTab =
    SHOWCASE_TABS.find((tab) => tab.id === activeTabId) ?? SHOWCASE_TABS[0];

  const scrollToSection = (sectionId: string) => {
    setMobileMenuOpen(false);
    const el = document.getElementById(sectionId);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  return (
    <div className="min-h-screen bg-white text-[#0F172A]">
      {/* Apple-Style Sticky Frosted-Glass Navigation */}
      <header className="sticky top-0 z-50 h-16 border-b border-slate-200/70 bg-white/80 backdrop-blur-xl">
        <div className="mx-auto flex h-full max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link
            to="/"
            className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
          >
            <BrandMark className="h-7 w-7" />
            <span className="text-[17px] font-semibold tracking-[-0.02em] text-[#0F172A]">
              BaseWise
            </span>
          </Link>

          <nav
            className="hidden items-center gap-6 text-[15px] font-medium text-slate-600 md:flex"
            aria-label="Primary navigation"
          >
            {[
              { id: "capabilities", label: "Capabilities" },
              { id: "guardrails", label: "Security & Guardrails" },
              { id: "architecture", label: "Architecture" },
              { id: "faq", label: "FAQ" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => scrollToSection(item.id)}
                className="relative rounded-full px-3 py-1.5 hover:bg-slate-100/80 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="hidden items-center gap-3 md:flex">
            {isAuthenticated ? (
              <>
                <Link
                  to="/history"
                  className="rounded-full px-4 py-2 text-[14px] font-medium text-slate-600 hover:bg-slate-100 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  History
                </Link>
                <Link
                  to="/workspace"
                  className="btn-tactile btn-shimmer inline-flex items-center gap-1.5 rounded-full bg-sky-600 px-5 py-2.5 text-[14px] font-medium text-white shadow-sm hover:bg-sky-700"
                >
                  <span>Go to Workspace</span>
                  <ArrowRight className="h-4 w-4" strokeWidth={2} />
                </Link>
              </>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-full px-4 py-2 text-[14px] font-medium text-slate-700 hover:bg-slate-100 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="btn-tactile btn-shimmer inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-5 py-2.5 text-[14px] font-medium text-white shadow-sm hover:bg-slate-800"
                >
                  <span>Get Started</span>
                  <ArrowRight className="h-4 w-4" strokeWidth={2} />
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className="btn-tactile inline-flex items-center justify-center rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-50 md:hidden"
            aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
          >
            {mobileMenuOpen ? (
              <X className="h-4 w-4" strokeWidth={1.75} />
            ) : (
              <Menu className="h-4 w-4" strokeWidth={1.75} />
            )}
          </button>
        </div>

        {/* Mobile Menu */}
        {mobileMenuOpen && (
          <div className="border-t border-slate-200/80 bg-white/95 px-4 py-4 backdrop-blur-xl md:hidden">
            <div className="flex flex-col gap-1.5 text-[15px] font-medium text-slate-700">
              <button
                type="button"
                onClick={() => scrollToSection("capabilities")}
                className="rounded-lg px-3 py-2.5 text-left hover:bg-slate-100"
              >
                Capabilities
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("guardrails")}
                className="rounded-lg px-3 py-2.5 text-left hover:bg-slate-100"
              >
                Security &amp; Guardrails
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("architecture")}
                className="rounded-lg px-3 py-2.5 text-left hover:bg-slate-100"
              >
                Architecture
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("faq")}
                className="rounded-lg px-3 py-2.5 text-left hover:bg-slate-100"
              >
                FAQ
              </button>
              <div className="mt-3 flex items-center gap-2.5 border-t border-slate-200 pt-3">
                {isAuthenticated ? (
                  <Link
                    to="/workspace"
                    onClick={() => setMobileMenuOpen(false)}
                    className="btn-tactile btn-shimmer inline-flex w-full items-center justify-center gap-1.5 rounded-full bg-sky-600 px-5 py-2.5 text-[14px] font-medium text-white"
                  >
                    <span>Go to Workspace</span>
                    <ArrowRight className="h-4 w-4" strokeWidth={2} />
                  </Link>
                ) : (
                  <>
                    <Link
                      to="/login"
                      onClick={() => setMobileMenuOpen(false)}
                      className="inline-flex flex-1 items-center justify-center rounded-full border border-slate-200 px-4 py-2.5 text-[14px] font-medium text-slate-700"
                    >
                      Sign In
                    </Link>
                    <Link
                      to="/register"
                      onClick={() => setMobileMenuOpen(false)}
                      className="btn-tactile btn-shimmer inline-flex flex-1 items-center justify-center rounded-full bg-slate-900 px-4 py-2.5 text-[14px] font-medium text-white"
                    >
                      Get Started
                    </Link>
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </header>

      <main>
        {/* Hero Section */}
        <section className="hero-radial border-b border-slate-200/80 py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="mx-auto max-w-3xl text-center">
              <div className="inline-flex items-center gap-2 rounded-full border border-sky-200/80 bg-sky-50/90 px-4 py-1.5 text-[13px] font-medium text-sky-800">
                <Database className="h-3.5 w-3.5 text-sky-600" strokeWidth={1.75} />
                <span>PostgreSQL &amp; Supabase Natural-Language Workbench</span>
              </div>

              <h1 className="type-display-hero mt-6 text-[#0F172A]">
                Natural-language SQL, engineered with deterministic guardrails.
              </h1>

              <p className="mx-auto mt-6 max-w-2xl text-[16px] leading-[1.6] text-slate-600 sm:text-[18px]">
                Translate plain-English questions into schema-accurate PostgreSQL queries with
                SQLGlot AST risk scoring, transactional dry-run mutation approvals, and
                automatic Groq-to-Gemini failover.
              </p>

              <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
                <Link
                  to={isAuthenticated ? "/workspace" : "/register"}
                  className="btn-tactile btn-shimmer inline-flex items-center gap-2 rounded-full bg-sky-600 px-6 py-3 text-[15px] font-medium text-white shadow-sm hover:bg-sky-700"
                >
                  <TerminalSquare className="h-4 w-4" strokeWidth={1.75} />
                  <span>Launch Workbench</span>
                </Link>

                <button
                  type="button"
                  onClick={() => scrollToSection("architecture")}
                  className="btn-tactile inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-6 py-3 text-[15px] font-medium text-slate-700 shadow-xs hover:border-slate-300 hover:bg-slate-50"
                >
                  <span>Explore Architecture</span>
                  <ArrowRight className="h-4 w-4 text-slate-400" strokeWidth={1.75} />
                </button>
              </div>
            </div>

            {/* Interactive Live Product Preview Frame */}
            <RevealBlock className="mx-auto mt-14 max-w-5xl">
              <div className="surface-elevated overflow-hidden rounded-2xl transition-transform duration-300 hover:-translate-y-0.5">
                {/* Browser / Workbench Chrome */}
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 bg-[#F8FAFC] px-5 py-3.5">
                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                    <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                    <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                    <span className="ml-2 font-mono text-[12px] font-medium text-slate-500">
                      basewise / workspace
                    </span>
                  </div>

                  {/* Interactive Scenario Switcher */}
                  <div
                    className="flex flex-wrap items-center gap-1 rounded-xl border border-slate-200/90 bg-white p-1"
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
                          className={`rounded-lg px-3 py-1.5 text-[12px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40 ${
                            active
                              ? "bg-[#0F172A] text-white shadow-xs"
                              : "text-slate-600 hover:bg-slate-100 hover:text-[#0F172A]"
                          }`}
                        >
                          {tab.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Showcase Body */}
                <div className="space-y-4 bg-[#F8FAFC]/70 p-5 sm:p-6">
                  {/* Prompt + Provider Metadata Row */}
                  <div className="surface-card flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <Sparkles className="h-4 w-4 shrink-0 text-[#0284C7]" strokeWidth={1.75} />
                      <span className="text-[15px] font-medium text-[#0F172A]">
                        {activeTab.question}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 font-mono text-[12px] tabular-nums">
                      <span className="inline-flex items-center gap-1.5 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-0.5 font-medium text-sky-800">
                        <Cpu className="h-3 w-3" strokeWidth={1.75} />
                        <span>{activeTab.providerLabel}</span>
                      </span>
                      {activeTab.retryBadge && (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800">
                          <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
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

                  {/* Result or Dry-Run Gate Preview */}
                  {activeTab.dryRunMeta ? (
                    <div className="rounded-xl border border-amber-300 bg-amber-50/90 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-[14px] font-semibold text-[#0F172A]">
                          <ShieldAlert className="h-4 w-4 text-amber-600" strokeWidth={1.75} />
                          <span>Mutation Approval Required (Dry-Run Rolled Back)</span>
                        </div>
                        <span className="rounded-md border border-slate-300 bg-white px-2.5 py-0.5 font-mono text-[12px] font-medium text-slate-800 tabular-nums">
                          Est. {activeTab.dryRunMeta.estimatedRows} rows affected
                        </span>
                      </div>
                      <ul className="mt-2.5 list-disc space-y-1 pl-6 text-[14px] text-slate-700">
                        {activeTab.dryRunMeta.reasons.map((reason) => (
                          <li key={reason}>{reason}</li>
                        ))}
                      </ul>
                      <p className="mt-2.5 text-[13px] text-slate-600">{activeTab.note}</p>
                    </div>
                  ) : (
                    activeTab.columns &&
                    activeTab.rows && (
                      <div className="surface-card overflow-hidden rounded-xl">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 bg-slate-50/80 px-4 py-2.5 text-[13px] text-slate-600">
                          <span className="font-medium text-slate-700">{activeTab.note}</span>
                          <span className="rounded-md border border-slate-200 bg-white px-2.5 py-0.5 font-mono text-[12px] tabular-nums">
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
                            <thead className="border-b border-slate-200 bg-slate-100/80">
                              <tr>
                                <th className="w-10 border-r border-slate-200 px-3 py-2 text-right font-mono text-[12px] font-medium text-slate-400">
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
                                      className={`border-r border-slate-200 px-3.5 py-2 font-mono text-[12px] font-semibold text-slate-700 last:border-r-0 ${
                                        isMultiNum ? "text-right" : "text-left"
                                      }`}
                                    >
                                      {col}
                                    </th>
                                  );
                                })}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                              {activeTab.rows.map((row, rowIdx) => (
                                <tr key={rowIdx} className="hover:bg-slate-50/90">
                                  <td className="border-r border-slate-200 bg-slate-50/40 px-3 py-2.5 text-right font-mono text-[12px] text-slate-400 tabular-nums">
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
                                        className={`border-r border-slate-200 px-3.5 py-2.5 font-mono text-[13px] text-slate-800 tabular-nums last:border-r-0 ${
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
            </RevealBlock>
          </div>
        </section>

        {/* Bento Capability Grid */}
        <section
          id="capabilities"
          className="scroll-mt-20 border-b border-slate-200/80 bg-[#F8FAFC] py-24"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <RevealBlock className="max-w-2xl">
              <p className="text-[12px] font-semibold tracking-wider text-sky-600 uppercase">
                Capabilities
              </p>
              <h2 className="type-section-heading mt-2 text-[#0F172A]">
                Built like a database console, powered by resilient AI.
              </h2>
              <p className="mt-4 text-[16px] leading-[1.6] text-slate-600">
                Every layer between your prompt and PostgreSQL is explicit, inspectable, and
                deterministic—no hidden auto-commits or shared connection state.
              </p>
            </RevealBlock>

            <div className="mt-12 grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
              {BENTO_CAPABILITIES.map((cap, idx) => {
                const Icon = cap.icon;
                return (
                  <RevealBlock key={cap.title} delayMs={idx * 55}>
                    <div className="surface-card card-interactive group relative flex h-full flex-col justify-between overflow-hidden rounded-2xl p-6">
                      <div
                        className={`pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b ${cap.accent}`}
                        aria-hidden="true"
                      />
                      <div className="relative">
                        <div className="flex items-center justify-between">
                          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200/80 bg-[#F8FAFC] text-sky-600">
                            <Icon className="h-5 w-5" strokeWidth={1.75} />
                          </span>
                          <span className="rounded-full border border-slate-200/80 bg-[#F8FAFC] px-2.5 py-0.5 font-mono text-[12px] font-medium text-slate-500">
                            {cap.tag}
                          </span>
                        </div>
                        <h3 className="mt-5 text-[17px] font-semibold tracking-tight text-[#0F172A]">
                          {cap.title}
                        </h3>
                        <p className="mt-2.5 text-[15px] leading-[1.6] text-slate-600">
                          {cap.description}
                        </p>
                      </div>
                    </div>
                  </RevealBlock>
                );
              })}
            </div>
          </div>
        </section>

        {/* Security & Architecture Section */}
        <section
          id="guardrails"
          className="scroll-mt-20 border-b border-slate-200/80 bg-white py-24"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:items-start">
              <RevealBlock className="lg:col-span-5">
                <p className="text-[12px] font-semibold tracking-wider text-sky-600 uppercase">
                  Security &amp; Guardrails
                </p>
                <h2 className="type-section-heading mt-2 text-[#0F172A]">
                  Zero blind execution between prompt and Postgres.
                </h2>
                <p className="mt-4 text-[16px] leading-[1.6] text-slate-600">
                  Before any generated SQL touches your PostgreSQL database, BaseWise validates
                  intent, scores structural risk in SQLGlot, enforces per-user session boundaries,
                  and pauses write operations for dry-run inspection.
                </p>

                <ul className="mt-7 space-y-3.5 text-[15px] leading-[1.6] text-slate-700">
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2
                      className="mt-1 h-4 w-4 shrink-0 text-emerald-600"
                      strokeWidth={2}
                    />
                    <span>
                      Disconnected accounts strictly receive HTTP 400 on query and schema routes.
                    </span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2
                      className="mt-1 h-4 w-4 shrink-0 text-emerald-600"
                      strokeWidth={2}
                    />
                    <span>
                      DDL, stacked statements, comments, and unscoped DML never leave the AST gate.
                    </span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2
                      className="mt-1 h-4 w-4 shrink-0 text-emerald-600"
                      strokeWidth={2}
                    />
                    <span>
                      Signing out tears down active database connections and cached schemas
                      immediately.
                    </span>
                  </li>
                </ul>
              </RevealBlock>

              <div id="architecture" className="scroll-mt-24 lg:col-span-7">
                <RevealBlock delayMs={80}>
                  <div className="surface-card rounded-2xl bg-[#F8FAFC] p-6">
                    <div className="flex items-center justify-between border-b border-slate-200/80 pb-4">
                      <div className="flex items-center gap-2">
                        <GitBranch className="h-4 w-4 text-sky-600" strokeWidth={1.75} />
                        <span className="text-[12px] font-semibold tracking-wider text-slate-600 uppercase">
                          Execution Pipeline Architecture
                        </span>
                      </div>
                      <span className="font-mono text-[12px] text-slate-500">
                        FastAPI · SQLGlot · psycopg
                      </span>
                    </div>

                    <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
                      {ARCHITECTURE_STEPS.map((item) => (
                        <div
                          key={item.step}
                          className="surface-card card-interactive rounded-xl p-4"
                        >
                          <div className="font-mono text-[12px] font-semibold text-sky-600">
                            STAGE {item.step}
                          </div>
                          <h3 className="mt-1.5 text-[15px] font-semibold text-[#0F172A]">
                            {item.title}
                          </h3>
                          <p className="mt-1.5 text-[14px] leading-[1.6] text-slate-600">
                            {item.detail}
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                </RevealBlock>
              </div>
            </div>
          </div>
        </section>

        {/* Interactive FAQ Accordion */}
        <section id="faq" className="scroll-mt-20 bg-white py-24">
          <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8">
            <RevealBlock className="text-center">
              <p className="text-[12px] font-semibold tracking-wider text-sky-600 uppercase">
                Frequently Asked Questions
              </p>
              <h2 className="type-section-heading mt-2 text-[#0F172A]">
                Technical clarity before you connect.
              </h2>
            </RevealBlock>

            <RevealBlock delayMs={60}>
              <div className="surface-card mt-12 divide-y divide-slate-200/80 overflow-hidden rounded-2xl">
                {FAQ_ITEMS.map((item, idx) => {
                  const isOpen = openFaqIdx === idx;
                  return (
                    <div key={item.question}>
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => setOpenFaqIdx(isOpen ? null : idx)}
                        className="flex w-full items-center justify-between gap-4 px-6 py-5 text-left transition hover:bg-[#F8FAFC] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky-600/40"
                      >
                        <span className="text-[15px] font-semibold text-[#0F172A] sm:text-[16px]">
                          {item.question}
                        </span>
                        <ChevronDown
                          className={`h-4 w-4 shrink-0 text-slate-400 transition-transform duration-200 ${
                            isOpen ? "rotate-180 text-sky-600" : ""
                          }`}
                          strokeWidth={2}
                        />
                      </button>
                      <div className="accordion-panel" data-open={isOpen ? "true" : "false"}>
                        <div className="accordion-inner">
                          <p className="px-6 pb-5 text-[15px] leading-[1.6] text-slate-600">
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
      </main>

      <Footer onSectionClick={scrollToSection} />
    </div>
  );
}
