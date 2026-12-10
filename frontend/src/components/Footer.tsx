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
      className="scroll-reveal border-t border-[#E5E5E5] bg-white"
    >
      <div className="mx-auto max-w-6xl px-4 pt-16 pb-8 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-10 md:grid-cols-12">
          {/* Brand Lockup + Guardrail Status */}
          <div className="md:col-span-4">
            <Link
              to="/"
              className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
            >
              <BrandMark className="h-7 w-7" />
              <span className="font-display text-[18px] font-medium tracking-[-0.02em] text-[#151515]">
                BaseWise
              </span>
            </Link>
            <div className="mt-4 inline-flex items-center gap-2 text-[13px] font-medium text-[#3A3B3C]">
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#00BBCB] opacity-70 motion-reduce:animate-none" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-[#00BBCB]" />
              </span>
              <span>All guardrails operational</span>
            </div>
            <p className="mt-3 text-[13px] text-[#646567]">
              © 2026 BaseWise. All rights reserved.
            </p>
          </div>

          {/* Column 1: Product */}
          <div className="md:col-span-2">
            <ul className="space-y-2.5 text-[14px] text-[#3A3B3C]">
              <li>
                <Link
                  to="/workspace"
                  className="rounded hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Workbench
                </Link>
              </li>
              <li>
                <Link
                  to="/history"
                  className="rounded hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Query History
                </Link>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("capabilities")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Capabilities
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("faq")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  FAQ
                </button>
              </li>
            </ul>
          </div>

          {/* Column 2: Security & Guardrails */}
          <div className="md:col-span-2">
            <ul className="space-y-2.5 text-[14px] text-[#3A3B3C]">
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("capabilities")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  AST Risk Scoring
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("architecture")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  HITL Dry-Run
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("capabilities")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  User Isolation
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("faq")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  OWASP Exports
                </button>
              </li>
            </ul>
          </div>

          {/* Column 3: Architecture */}
          <div className="md:col-span-2">
            <ul className="space-y-2.5 text-[14px] text-[#3A3B3C]">
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("architecture")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Branching Flow
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("architecture")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Groq + Gemini
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("architecture")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  TTL Schema Cache
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => handleAnchorClick("faq")}
                  className="rounded text-left hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Session Pooler
                </button>
              </li>
            </ul>
          </div>

          {/* Column 4: Account */}
          <div className="md:col-span-2">
            <ul className="space-y-2.5 text-[14px] text-[#3A3B3C]">
              {isAuthenticated ? (
                <>
                  <li>
                    <Link
                      to="/workspace"
                      className="rounded font-medium text-[#151515] underline decoration-[#00BBCB] decoration-2 underline-offset-4 hover:text-[#3A3B3C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                    >
                      Go to Workspace
                    </Link>
                  </li>
                  <li>
                    <Link
                      to="/history"
                      className="rounded hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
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
                      className="rounded hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                    >
                      Log in
                    </Link>
                  </li>
                  <li>
                    <Link
                      to="/register"
                      className="rounded hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                    >
                      Create Account
                    </Link>
                  </li>
                </>
              )}
            </ul>
          </div>
        </div>
      </div>

      {/* Signature Giant Bottom Wordmark with Diagonal Prism Ribbon */}
      <div className="mx-auto max-w-6xl overflow-hidden px-4 pt-4 sm:px-6 lg:px-8">
        <svg
          viewBox="0 0 1200 210"
          className="block h-auto w-full select-none"
          aria-hidden="true"
        >
          <defs>
            <mask id="bwWordmarkMask">
              <rect width="1200" height="210" fill="black" />
              <text
                x="10"
                y="182"
                fill="white"
                fontFamily="Sora, Inter, sans-serif"
                fontSize="210"
                fontWeight="600"
                letterSpacing="-8"
              >
                BaseWise
              </text>
            </mask>
          </defs>

          <g mask="url(#bwWordmarkMask)">
            <rect width="1200" height="210" fill="#151515" />
            {/* Diagonal prism ribbon sweeping across the right letters */}
            <polygon points="620,165 1200,55 1200,100 620,210" fill="#00BBCB" />
            <polygon points="620,195 1200,85 1200,130 620,240" fill="#F59E0B" />
            <polygon points="620,225 1200,115 1200,160 620,270" fill="#FB7185" />
          </g>
        </svg>
      </div>
    </footer>
  );
}
