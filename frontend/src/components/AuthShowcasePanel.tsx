import { Link } from "react-router-dom";
import { Database, KeyRound, ShieldCheck } from "lucide-react";
import { BrandMark } from "./BrandMark";

const SECURITY_GUARANTEES = [
  {
    icon: KeyRound,
    title: "Argon2id + Rotating JWT Sessions",
    detail: "Memory-hard password hashing paired with single-use refresh token rotation.",
  },
  {
    icon: Database,
    title: "Per-User Isolated Postgres Connections",
    detail: "Connections and schema caches remain strictly scoped to your user_id and tear down on sign-out.",
  },
  {
    icon: ShieldCheck,
    title: "AST Risk-Scored SQL Guardrails",
    detail: "SQLGlot AST validation and transactional dry-run rollbacks inspect every mutation before commit.",
  },
];

export function AuthShowcasePanel() {
  return (
    <aside className="auth-showcase-grid relative flex flex-col justify-between border-b border-slate-800/80 px-8 py-10 text-white lg:col-span-5 lg:border-r lg:border-b-0 lg:px-12 lg:py-14">
      <div>
        <Link
          to="/"
          className="inline-flex items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0EA5E9]"
        >
          <BrandMark className="h-8 w-8" />
          <span className="text-[18px] font-semibold tracking-[-0.02em] text-white">
            BaseWise
          </span>
        </Link>

        <h2 className="mt-10 text-[28px] leading-[1.2] font-semibold tracking-[-0.025em] text-white sm:text-[32px]">
          Guarded PostgreSQL intelligence, isolated per session.
        </h2>
        <p className="mt-4 max-w-md text-[15px] leading-[1.6] text-slate-300">
          Connect your PostgreSQL or Supabase database, inspect schemas securely, and run
          natural-language analytics with deterministic AST protection.
        </p>
      </div>

      <div className="mt-10 space-y-5 border-t border-slate-800/90 pt-8">
        {SECURITY_GUARANTEES.map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.title} className="flex items-start gap-3.5">
              <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-700/80 bg-slate-900/80 text-indigo-400">
                <Icon className="h-4 w-4" strokeWidth={1.75} />
              </span>
              <div>
                <h3 className="text-[14px] font-semibold text-slate-100">{item.title}</h3>
                <p className="mt-0.5 text-[13px] leading-[1.55] text-slate-400">
                  {item.detail}
                </p>
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
}
