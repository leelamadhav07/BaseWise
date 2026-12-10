import { useState } from "react";
import { Check, Database, History, MessageSquare, ShieldCheck, Sparkles } from "lucide-react";
import { useScrollReveal } from "../hooks/useScrollReveal";

type WorkflowMode = "select" | "mutation" | "history";

interface StageExplanation {
  id: WorkflowMode;
  title: string;
  description: string;
}

const STAGE_EXPLANATIONS: StageExplanation[] = [
  {
    id: "select",
    title: "Ask & introspect",
    description:
      "Every prompt verifies an active user_id PostgreSQL connection, reads your 300s TTL schema cache, and generates SQL via Groq with automatic Gemini failover.",
  },
  {
    id: "mutation",
    title: "Branching AST & dry-run",
    description:
      "SQLGlot scores structural risk 0–100. Reads execute immediately; scoped UPDATE/DELETE queries branch into a rolled-back dry-run requiring a HITL confirmation token.",
  },
  {
    id: "history",
    title: "Persisted per-user history",
    description:
      "Every executed, confirmed, or blocked query converges into isolated SQLite WAL history for 3-turn follow-up context, one-click re-runs, and OWASP-safe CSV/JSON exports.",
  },
];

const TRACE_CONTENT: Record<
  WorkflowMode,
  {
    header: string;
    prompt: string;
    step1Title: string;
    step1Detail: string;
    step2Prompt: string;
    step2Title: string;
    step2Detail: string;
    followUpPlaceholder: string;
  }
> = {
  select: {
    header: "BaseWise Studio Trace",
    prompt: "Show top 10 customers by total order value from orders and customers.",
    step1Title: "Schema & AST Guard · 142ms",
    step1Detail:
      "TTL schema cache hit. Groq generated SELECT; SQLGlot scored risk 5/100 (low).",
    step2Prompt: "Filter those to completed orders only",
    step2Title: "Executed & Logged · 14.2ms",
    step2Detail:
      "Multi-turn context applied (last 3 turns). 10 rows returned and saved to query_history.",
    followUpPlaceholder: "Ask a follow-up query (3-turn context)...",
  },
  mutation: {
    header: "HITL Dry-Run Trace",
    prompt: "Archive pending orders created before 2024 for customer 42.",
    step1Title: "Dry-Run Rolled Back · 38ms",
    step1Detail:
      "SQLGlot flagged scoped UPDATE (risk 52/100). BEGIN ... ROLLBACK estimated 3 rows affected.",
    step2Prompt: "Approve & Commit (confirmation_token)",
    step2Title: "Confirmed & Recorded · 19.4ms",
    step2Detail:
      "Single-use token verified for user_id. 3 rows committed and recorded as confirmed.",
    followUpPlaceholder: "Inspect mutation or stage next query...",
  },
  history: {
    header: "History & Export Trace",
    prompt: "Re-run query #48 and export sanitized results as CSV.",
    step1Title: "Per-User Isolation Verified",
    step1Detail:
      "Active Postgres connection confirmed for user_id. Re-executed through full SQLGlot AST gate.",
    step2Prompt: "GET /history/48/export?format=csv",
    step2Title: "OWASP CSV Exported",
    step2Detail:
      "Formula-injection cells escaped (=, +, -, @). Saved safely as basewise_query_48.csv.",
    followUpPlaceholder: "Search or filter query_history...",
  },
};

export function BranchingArchitectureSection() {
  const { ref, isVisible } = useScrollReveal<HTMLDivElement>({ threshold: 0.12 });
  const [activeMode, setActiveMode] = useState<WorkflowMode>("select");

  const trace = TRACE_CONTENT[activeMode];

  return (
    <section
      id="architecture"
      className="scroll-mt-24 border-b border-[#E5E5E5] bg-white py-20"
    >
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="mb-10 max-w-2xl">
          <div className="inline-flex items-center gap-2 text-[14px] font-medium text-[#3A3B3C]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#F59E0B]" />
            <span>Execution architecture</span>
          </div>
          <h2 className="type-section-heading mt-2.5">
            From natural-language prompt to persisted history.
          </h2>
          <p className="mt-3 text-[16px] leading-[1.6] text-[#646567]">
            Every query follows a deterministic, inspectable pipeline—branching safely for
            read analytics, dry-run mutations, and AST protection before converging into your
            per-user history log.
          </p>
        </div>

        {/* Neon-Style 3-Column Dark Architectural Showcase */}
        <div
          ref={ref}
          data-visible={isVisible ? "true" : "false"}
          className="branch-diagram overflow-hidden rounded-2xl border border-[#E5E5E5] bg-[#0A0A0A] text-white"
        >
          <div className="grid grid-cols-1 lg:grid-cols-12">
            {/* Column 1: Interactive Workflow Explanations */}
            <div className="flex flex-col justify-center divide-y divide-white/10 border-b border-white/10 lg:col-span-3 lg:border-r lg:border-b-0">
              {STAGE_EXPLANATIONS.map((stage) => {
                const selected = activeMode === stage.id;
                return (
                  <button
                    key={stage.id}
                    type="button"
                    onMouseEnter={() => setActiveMode(stage.id)}
                    onClick={() => setActiveMode(stage.id)}
                    className={`p-6 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#00BBCB]/50 ${
                      selected ? "bg-white/[0.04]" : "hover:bg-white/[0.02]"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          selected ? "bg-[#00BBCB]" : "bg-white/25"
                        }`}
                      />
                      <h3 className="font-display text-[17px] font-medium text-white">
                        {stage.title}
                      </h3>
                    </div>
                    <p className="mt-2.5 text-[13px] leading-[1.6] text-slate-400">
                      {stage.description}
                    </p>
                  </button>
                );
              })}
            </div>

            {/* Column 2: Vertical SVG Branching Trunk (ask_query -> branches -> query_history) */}
            <div className="branch-canvas-grid relative flex flex-col items-center justify-between border-b border-white/10 px-4 py-8 lg:col-span-5 lg:border-r lg:border-b-0">
              {/* Top Root Pill: ask_query */}
              <div className="relative z-10 inline-flex items-center gap-2 rounded-full bg-white px-4 py-1.5 font-mono text-[12px] font-medium text-[#151515] shadow-xs">
                <Database className="h-3.5 w-3.5 text-[#151515]" strokeWidth={2} />
                <span>ask_query</span>
              </div>

              {/* Upper SVG Branching Curves */}
              <svg
                viewBox="0 0 360 92"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
                className="h-20 w-full max-w-[360px]"
                aria-hidden="true"
              >
                {/* Center continuous trunk */}
                <path
                  d="M180 0 L180 92"
                  stroke={activeMode === "history" ? "#00BBCB" : "#27272A"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
                {/* Left branch: select-read */}
                <path
                  d="M180 12 C180 48, 84 44, 84 92"
                  stroke={activeMode === "select" ? "#00BBCB" : "#3F3F46"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
                {activeMode === "select" && (
                  <path
                    d="M180 12 C180 48, 84 44, 84 92"
                    stroke="#A5F3FC"
                    strokeWidth="2"
                    strokeLinecap="round"
                    className="branch-packet-flow"
                  />
                )}
                {/* Right branch: hitl-mutation */}
                <path
                  d="M180 12 C180 48, 276 44, 276 92"
                  stroke={activeMode === "mutation" ? "#F59E0B" : "#3F3F46"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
                {activeMode === "mutation" && (
                  <path
                    d="M180 12 C180 48, 276 44, 276 92"
                    stroke="#FDE68A"
                    strokeWidth="2"
                    strokeLinecap="round"
                    className="branch-packet-flow"
                  />
                )}
              </svg>

              {/* Branch Pills + Step Checklists */}
              <div className="relative z-10 grid w-full max-w-[380px] grid-cols-2 gap-3">
                {/* Left Branch: select-read */}
                <div
                  onMouseEnter={() => setActiveMode("select")}
                  onClick={() => setActiveMode("select")}
                  className="flex cursor-pointer flex-col items-center"
                >
                  <div
                    className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 font-mono text-[11px] font-medium transition-colors ${
                      activeMode === "select"
                        ? "bg-white text-[#151515]"
                        : "bg-[#27272A] text-slate-300"
                    }`}
                  >
                    <ShieldCheck
                      className={`h-3 w-3 ${
                        activeMode === "select" ? "text-[#00BBCB]" : "text-slate-400"
                      }`}
                      strokeWidth={2}
                    />
                    <span>select-read</span>
                  </div>

                  <ul className="mt-4 space-y-2 font-mono text-[11px] text-slate-300">
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-emerald-500/20 text-emerald-400">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>schema-ttl</span>
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-emerald-500/20 text-emerald-400">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>groq-gemini</span>
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-[#00BBCB]/20 text-[#00BBCB]">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>ast-guard-pass</span>
                    </li>
                  </ul>
                </div>

                {/* Right Branch: hitl-mutation */}
                <div
                  onMouseEnter={() => setActiveMode("mutation")}
                  onClick={() => setActiveMode("mutation")}
                  className="flex cursor-pointer flex-col items-center"
                >
                  <div
                    className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 font-mono text-[11px] font-medium transition-colors ${
                      activeMode === "mutation"
                        ? "bg-white text-[#151515]"
                        : "bg-[#27272A] text-slate-300"
                    }`}
                  >
                    <Sparkles
                      className={`h-3 w-3 ${
                        activeMode === "mutation" ? "text-[#F59E0B]" : "text-slate-400"
                      }`}
                      strokeWidth={2}
                    />
                    <span>hitl-mutation</span>
                  </div>

                  <ul className="mt-4 space-y-2 font-mono text-[11px] text-slate-300">
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-amber-500/20 text-amber-300">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>dry-run-rollback</span>
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-amber-500/20 text-amber-300">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>token-confirm</span>
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] bg-white/10 text-slate-400">
                        <Check className="h-2.5 w-2.5" strokeWidth={2.5} />
                      </span>
                      <span>block-or-heal</span>
                    </li>
                  </ul>
                </div>
              </div>

              {/* Lower SVG Convergence Curves -> query_history */}
              <svg
                viewBox="0 0 360 88"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
                className="h-18 w-full max-w-[360px]"
                aria-hidden="true"
              >
                <path
                  d="M180 0 L180 88"
                  stroke={activeMode === "history" ? "#00BBCB" : "#27272A"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
                <path
                  d="M84 0 C84 44, 180 42, 180 88"
                  stroke={activeMode === "select" || activeMode === "history" ? "#00BBCB" : "#3F3F46"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
                <path
                  d="M276 0 C276 44, 180 42, 180 88"
                  stroke={activeMode === "mutation" || activeMode === "history" ? "#F59E0B" : "#3F3F46"}
                  strokeWidth="1.5"
                  className="branch-path"
                />
              </svg>

              {/* Bottom Convergence Pill: query_history */}
              <button
                type="button"
                onMouseEnter={() => setActiveMode("history")}
                onClick={() => setActiveMode("history")}
                className={`relative z-10 inline-flex items-center gap-2 rounded-full px-4 py-1.5 font-mono text-[12px] font-medium transition-colors ${
                  activeMode === "history"
                    ? "bg-[#00BBCB] text-[#0A0A0A]"
                    : "border border-white/15 bg-[#16181D] text-slate-200 hover:border-white/30"
                }`}
              >
                <History className="h-3.5 w-3.5" strokeWidth={2} />
                <span>query_history</span>
                <span className="opacity-70">· WAL</span>
              </button>
            </div>

            {/* Column 3: Neon-Style Live Execution Trace Pane */}
            <div className="flex flex-col justify-between bg-[#0F1115] p-5 lg:col-span-4">
              <div>
                <div className="flex items-center justify-between border-b border-white/10 pb-3">
                  <div className="flex items-center gap-2 font-mono text-[12px] text-slate-300">
                    <MessageSquare className="h-3.5 w-3.5 text-[#00BBCB]" strokeWidth={1.75} />
                    <span>{trace.header}</span>
                  </div>
                  <span className="h-2 w-2 rounded-full bg-[#00BBCB]" />
                </div>

                <div className="mt-4 space-y-3.5">
                  <div className="ml-auto max-w-[90%] rounded-xl border border-white/10 bg-[#1B1E26] px-3.5 py-2.5 text-[13px] leading-[1.5] text-slate-100">
                    {trace.prompt}
                  </div>

                  <div className="space-y-1 text-[13px]">
                    <div className="font-mono text-[11px] text-slate-400">
                      {trace.step1Title}
                    </div>
                    <p className="leading-[1.55] text-slate-300">{trace.step1Detail}</p>
                  </div>

                  <div className="ml-auto max-w-[90%] rounded-xl border border-white/10 bg-[#1B1E26] px-3.5 py-2 font-mono text-[12px] text-slate-200">
                    {trace.step2Prompt}
                  </div>

                  <div className="space-y-1 text-[13px]">
                    <div className="font-mono text-[11px] text-[#00BBCB]">
                      {trace.step2Title}
                    </div>
                    <p className="leading-[1.55] text-slate-300">{trace.step2Detail}</p>
                  </div>
                </div>
              </div>

              <div className="mt-6 rounded-xl border border-white/10 bg-[#16181D] px-3.5 py-2.5 font-mono text-[12px] text-slate-500">
                {trace.followUpPlaceholder}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
