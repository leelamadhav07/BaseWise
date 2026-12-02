export function SignatureFooter() {
  return (
    <footer className="border-t border-[#E2E8F0] bg-white/90 px-4 py-3 text-xs text-slate-500 sm:px-6">
      <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="font-semibold tracking-tight text-slate-700">
            BaseWise SQL Workbench
          </span>
          <span className="hidden text-slate-300 sm:inline">|</span>
          <span className="inline-flex items-center gap-1.5">
            <kbd className="rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
              ⌘/Ctrl + Enter
            </kbd>
            <span>Run query</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <kbd className="rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
              ⌘/Ctrl + K
            </kbd>
            <span>Focus prompt</span>
          </span>
        </div>

        {/* Pure-SVG Connected Data-Node Flow (honors prefers-reduced-motion) */}
        <div
          className="flex items-center gap-2 font-mono text-[11px] text-slate-500"
          aria-label="Execution pipeline: Schema to AST Guard to Postgres"
        >
          <span className="text-slate-600">Schema</span>
          <svg
            width="132"
            height="18"
            viewBox="0 0 132 18"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
            aria-hidden="true"
          >
            <line
              x1="10"
              y1="9"
              x2="122"
              y2="9"
              stroke="#CBD5E1"
              strokeWidth="1.25"
            />
            <line
              x1="10"
              y1="9"
              x2="122"
              y2="9"
              stroke="#0284C7"
              strokeWidth="1.25"
              className="basewise-flow-line"
            />
            <circle cx="10" cy="9" r="3.5" fill="#0F172A" stroke="#0284C7" strokeWidth="1.25" className="basewise-node-pulse" />
            <circle cx="66" cy="9" r="3.5" fill="#0F172A" stroke="#0284C7" strokeWidth="1.25" className="basewise-node-pulse basewise-node-pulse-delay-1" />
            <circle cx="122" cy="9" r="3.5" fill="#0F172A" stroke="#10B981" strokeWidth="1.25" className="basewise-node-pulse basewise-node-pulse-delay-2" />
          </svg>
          <span className="text-slate-600">AST Guard</span>
          <span className="text-slate-300">/</span>
          <span className="text-slate-700">Postgres</span>
        </div>
      </div>
    </footer>
  );
}
