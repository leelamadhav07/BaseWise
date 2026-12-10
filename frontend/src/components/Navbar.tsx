import { useState } from "react";
import { Link } from "react-router-dom";
import { Menu, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { BrandMark } from "./BrandMark";

interface NavbarProps {
  onSectionClick?: (sectionId: string) => void;
}

const NAV_SECTIONS = [
  { id: "capabilities", label: "Capabilities" },
  { id: "architecture", label: "Architecture" },
  { id: "guardrails", label: "Security" },
  { id: "faq", label: "FAQ" },
];

export function Navbar({ onSectionClick }: NavbarProps) {
  const { isAuthenticated } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleNavClick = (sectionId: string) => {
    setMobileMenuOpen(false);
    if (onSectionClick) {
      onSectionClick(sectionId);
      return;
    }
    const el = document.getElementById(sectionId);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  return (
    <div className="sticky top-4 z-50 px-4 sm:px-6">
      <header className="mx-auto max-w-5xl rounded-full border border-[#E5E5E5] bg-white/95 px-4 py-2 shadow-[0_8px_28px_-6px_rgba(15,23,42,0.08)] backdrop-blur-md sm:px-6">
        <div className="flex h-11 items-center justify-between gap-4">
          <Link
            to="/"
            className="inline-flex items-center gap-2.5 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
          >
            <BrandMark className="h-7 w-7" />
            <span className="font-display text-[18px] font-medium tracking-[-0.02em] text-[#151515]">
              BaseWise
            </span>
          </Link>

          <nav
            className="hidden items-center gap-6 text-[14px] font-medium text-[#646567] md:flex"
            aria-label="Primary navigation"
          >
            {NAV_SECTIONS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavClick(item.id)}
                className="rounded-full px-2 py-1 hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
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
                  className="px-2 py-1 text-[14px] font-medium text-[#646567] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  History
                </Link>
                <Link
                  to="/workspace"
                  className="inline-flex items-center rounded-full bg-[#151515] px-5 py-2 text-[14px] font-medium text-[#F9FAF5] transition hover:bg-[#2A2B2D] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                >
                  Go to Workspace
                </Link>
              </>
            ) : (
              <>
                <Link
                  to="/login"
                  className="px-2 py-1 text-[14px] font-medium text-[#151515] hover:text-[#646567] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                >
                  Log in
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center rounded-full bg-[#151515] px-5 py-2 text-[14px] font-medium text-[#F9FAF5] transition hover:bg-[#2A2B2D] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30 active:scale-[0.98]"
                >
                  Get Started
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className="inline-flex items-center justify-center rounded-full border border-[#E5E5E5] p-2 text-[#151515] hover:bg-[#F5F5F5] md:hidden"
            aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
          >
            {mobileMenuOpen ? (
              <X className="h-4 w-4" strokeWidth={1.75} />
            ) : (
              <Menu className="h-4 w-4" strokeWidth={1.75} />
            )}
          </button>
        </div>

        {/* Mobile Dropdown */}
        {mobileMenuOpen && (
          <div className="mt-2 border-t border-[#F0F0F0] pt-3 pb-2 md:hidden">
            <div className="flex flex-col gap-1 text-[15px] font-medium text-[#3A3B3C]">
              {NAV_SECTIONS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNavClick(item.id)}
                  className="rounded-lg px-3 py-2 text-left hover:bg-[#F5F5F5] hover:text-[#151515]"
                >
                  {item.label}
                </button>
              ))}
              <div className="mt-2 flex items-center gap-2.5 border-t border-[#F0F0F0] pt-3">
                {isAuthenticated ? (
                  <Link
                    to="/workspace"
                    onClick={() => setMobileMenuOpen(false)}
                    className="inline-flex w-full items-center justify-center rounded-full bg-[#151515] px-4 py-2.5 text-[14px] font-medium text-[#F9FAF5]"
                  >
                    Go to Workspace
                  </Link>
                ) : (
                  <>
                    <Link
                      to="/login"
                      onClick={() => setMobileMenuOpen(false)}
                      className="inline-flex flex-1 items-center justify-center rounded-full border border-[#DBDBDB] px-4 py-2.5 text-[14px] font-medium text-[#151515]"
                    >
                      Log in
                    </Link>
                    <Link
                      to="/register"
                      onClick={() => setMobileMenuOpen(false)}
                      className="inline-flex flex-1 items-center justify-center rounded-full bg-[#151515] px-4 py-2.5 text-[14px] font-medium text-[#F9FAF5]"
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
    </div>
  );
}
