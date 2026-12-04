import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useScrollReveal } from "../hooks/useScrollReveal";
import { BrandMark } from "./BrandMark";

interface FooterProps {
  onSectionClick?: (sectionId: string) => void;
}

export function Footer({ onSectionClick }: FooterProps) {
  const { isAuthenticated } = useAuth();
  const { ref, isVisible } = useScrollReveal<HTMLElement>();

  const handleAnchorClick = (sectionId: string) => {
    if (onSectionClick) {
      onSectionClick(sectionId);
      return;
    }
    const target = document.getElementById(sectionId);
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  return (
    <footer
      ref={ref}
      data-visible={isVisible ? "true" : "false"}
      className="scroll-reveal border-t border-slate-200/80 bg-[#F8FAFC]"
    >
      <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-10 md:grid-cols-12">
          {/* Brand Lockup */}
          <div className="md:col-span-5">
            <Link
              to="/"
              className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
            >
              <BrandMark className="h-7 w-7" />
              <span className="text-[17px] font-semibold tracking-[-0.02em] text-[#0F172A]">
                BaseWise
              </span>
            </Link>
            <p className="mt-3.5 max-w-sm text-[15px] leading-[1.6] text-slate-600">
              Deterministic, AST-guarded natural-language SQL workbench for PostgreSQL and
              Supabase—built with transactional dry-run gates, dual-engine LLM failover, and
              strict per-user session isolation.
            </p>
          </div>

          {/* Product */}
          <div className="md:col-span-2">
            <h3 className="text-[12px] font-semibold tracking-wider text-slate-400 uppercase">
              Product
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-[14px] text-slate-600">
              <li>
                <Link
                  to="/workspace"
                  className="rounded hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Workspace
                </Link>
              </li>
              <li>
                <Link
                  to="/history"
                  className="rounded hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Query History
                </Link>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("capabilities")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Capabilities
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("faq")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  FAQ
                </button>
              </li>
            </ul>
          </div>

          {/* Security & Stack */}
          <div className="md:col-span-3">
            <h3 className="text-[12px] font-semibold tracking-wider text-slate-400 uppercase">
              Security &amp; Stack
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-[14px] text-slate-600">
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("guardrails")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  AST SQL Guard
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("guardrails")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  HITL Dry-Run
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("architecture")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Groq + Gemini Failover
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("faq")}
                  className="rounded text-left hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                >
                  Session Pooler
                </button>
              </li>
            </ul>
          </div>

          {/* Account */}
          <div className="md:col-span-2">
            <h3 className="text-[12px] font-semibold tracking-wider text-slate-400 uppercase">
              Account
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-[14px] text-slate-600">
              {isAuthenticated ? (
                <>
                  <li>
                    <Link
                      to="/workspace"
                      className="rounded font-medium text-[#0284C7] hover:text-[#0369A1] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                    >
                      Go to Workspace
                    </Link>
                  </li>
                  <li>
                    <Link
                      to="/history"
                      className="rounded hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                    >
                      Saved Queries
                    </Link>
                  </li>
                </>
              ) : (
                <>
                  <li>
                    <Link
                      to="/login"
                      className="rounded hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                    >
                      Sign In
                    </Link>
                  </li>
                  <li>
                    <Link
                      to="/register"
                      className="rounded hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600/40"
                    >
                      Create Account
                    </Link>
                  </li>
                </>
              )}
            </ul>
          </div>
        </div>

        <div className="mt-12 flex flex-col items-start justify-between gap-3 border-t border-slate-200/80 pt-6 text-[13px] text-slate-500 sm:flex-row sm:items-center">
          <p>© 2026 BaseWise. Built for guarded PostgreSQL intelligence.</p>
          <p className="font-mono text-[12px] text-slate-400">
            SQLGlot AST · FastAPI · PostgreSQL · React
          </p>
        </div>
      </div>
    </footer>
  );
}
