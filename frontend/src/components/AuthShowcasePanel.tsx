import { Link } from "react-router-dom";
import { Check } from "lucide-react";
import { BrandMark } from "./BrandMark";

const SECURITY_GUARANTEES = [
  {
    title: "Argon2id + Rotating JWT Sessions",
    detail: "Memory-hard password hashing paired with single-use refresh token rotation.",
    accent: "text-[#00BBCB]",
  },
  {
    title: "Per-User Isolated Postgres Connections",
    detail:
      "Connections and schema caches remain strictly scoped to your user_id and tear down on sign-out.",
    accent: "text-[#F59E0B]",
  },
  {
    title: "AST Risk-Scored SQL Guardrails",
    detail:
      "SQLGlot AST validation and transactional dry-run rollbacks inspect every mutation before commit.",
    accent: "text-[#FB7185]",
  },
];

export function AuthShowcasePanel() {
  return (
    <aside className="relative flex flex-col justify-between overflow-hidden border-b border-[#E5E5E5] bg-gradient-to-br from-[#FFF5EB] via-[#FDF9F3] to-[#F4F7F7] px-8 py-10 lg:col-span-5 lg:border-r lg:border-b-0 lg:px-12 lg:py-14">
      <div
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 20% 15%, rgba(245, 158, 11, 0.12), transparent 45%), radial-gradient(circle at 85% 80%, rgba(0, 187, 203, 0.08), transparent 45%)",
        }}
        aria-hidden="true"
      />

      <div className="relative z-10">
        <Link
          to="/"
          className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
        >
          <BrandMark className="h-8 w-8" />
          <span className="font-display text-[18px] font-medium tracking-[-0.015em] text-[#151515]">
            BaseWise
          </span>
        </Link>

        <h2 className="font-display mt-10 text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[#151515] sm:text-[32px]">
          Guarded SQL intelligence for production databases.
        </h2>
        <p className="mt-4 max-w-md text-[15px] leading-[1.6] text-[#646567]">
          Connect your PostgreSQL or Supabase database, inspect schemas securely, and run
          natural-language analytics with deterministic AST protection.
        </p>
      </div>

      <div className="relative z-10 mt-10 space-y-5 border-t border-[#E5E5E5] pt-8">
        {SECURITY_GUARANTEES.map((item) => (
          <div key={item.title} className="flex items-start gap-3">
            <span
              className={`mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#E5E5E5] bg-white ${item.accent}`}
            >
              <Check className="h-3.5 w-3.5" strokeWidth={2.25} />
            </span>
            <div>
              <h3 className="font-sans text-[15px] font-semibold text-[#151515]">
                {item.title}
              </h3>
              <p className="mt-0.5 text-[14px] leading-[1.55] text-[#646567]">{item.detail}</p>
            </div>
          </div>
        ))}
      </div>
    </aside>
  );
}
