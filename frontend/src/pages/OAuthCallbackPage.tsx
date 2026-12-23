import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export function OAuthCallbackPage() {
  const { hydrateSessionFromTokens } = useAuth();
  const navigate = useNavigate();
  const handledRef = useRef(false);

  useEffect(() => {
    if (handledRef.current) return;
    handledRef.current = true;

    const rawHash = window.location.hash.startsWith("#")
      ? window.location.hash.slice(1)
      : window.location.hash;
    const params = new URLSearchParams(rawHash);
    const accessToken = params.get("access_token")?.trim() ?? "";
    const refreshToken = params.get("refresh_token")?.trim() ?? "";

    // Immediately scrub tokens from the browser address bar and history.
    window.history.replaceState(
      null,
      "",
      window.location.pathname + window.location.search,
    );

    if (!accessToken || !refreshToken) {
      navigate("/login?error=oauth_failed", { replace: true });
      return;
    }

    hydrateSessionFromTokens(accessToken, refreshToken)
      .then(() => {
        navigate("/workspace", { replace: true });
      })
      .catch(() => {
        navigate("/login?error=oauth_failed", { replace: true });
      });
  }, [hydrateSessionFromTokens, navigate]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] text-[#3A3B3C]">
      <div className="flex items-center gap-2.5 rounded-xl border border-[#E5E5E5] bg-white px-5 py-3.5 text-[14px] font-medium shadow-xs">
        <Loader2 className="h-4 w-4 animate-spin text-[#00BBCB]" strokeWidth={1.75} />
        <span>Completing sign-in...</span>
      </div>
    </div>
  );
}
