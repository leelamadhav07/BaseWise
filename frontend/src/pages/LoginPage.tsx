import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
} from "lucide-react";
import { ApiError } from "../api/client";
import { AuthShowcasePanel } from "../components/AuthShowcasePanel";
import { Footer } from "../components/Footer";
import { OAuthButtons } from "../components/OAuthButtons";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const routeState = location.state as {
    from?: { pathname?: string };
    registeredEmail?: string;
    registeredMessage?: string;
  } | null;
  const fromState = routeState?.from?.pathname;
  const redirectTarget = fromState && fromState !== "/login" ? fromState : "/workspace";
  const registeredMessage = routeState?.registeredMessage ?? null;
  const oauthError =
    new URLSearchParams(location.search).get("error") === "oauth_failed"
      ? "OAuth sign-in failed or returned invalid credentials. Please try again."
      : null;

  const [email, setEmail] = useState(routeState?.registeredEmail ?? "");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(oauthError);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429 && err.retryAfter) {
          setError(`${err.message} Retry after ${err.retryAfter}s.`);
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to reach the BaseWise API.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-white">
      <div className="grid flex-1 lg:grid-cols-12">
        <AuthShowcasePanel />

        <main className="prisma-arch-grid relative flex flex-col justify-center overflow-hidden px-4 py-12 sm:px-8 lg:col-span-7 lg:px-14">
          <div
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                "radial-gradient(circle at 80% 18%, rgba(251, 146, 60, 0.11), transparent 45%), radial-gradient(circle at 20% 85%, rgba(0, 187, 203, 0.07), transparent 45%)",
            }}
            aria-hidden="true"
          />
          <div className="relative z-10 mx-auto w-full max-w-[440px]">
            <Link
              to="/"
              className="mb-6 inline-flex items-center gap-1.5 rounded-md text-[14px] font-medium text-[#646567] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
            >
              <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
              <span>Back to BaseWise</span>
            </Link>

            <div className="surface-hairline rounded-xl p-8 sm:p-10">
              <div>
                <h1 className="font-display text-[28px] leading-[1.2] font-medium tracking-[-0.025em] text-[#151515]">
                  Sign in to your workbench
                </h1>
                <p className="mt-1.5 text-[15px] leading-[1.6] text-[#646567]">
                  Enter your credentials to inspect schemas and run guardrailed SQL.
                </p>
              </div>

              <form onSubmit={handleSubmit} className="mt-7 space-y-5">
                {registeredMessage && !error && (
                  <div className="flex items-start gap-2.5 rounded-lg border border-[#E5E5E5] bg-[#F4F7F7] px-3.5 py-3 text-[14px] text-[#151515]">
                    <CheckCircle2
                      className="mt-0.5 h-4 w-4 shrink-0 text-[#00BBCB]"
                      strokeWidth={2}
                    />
                    <span>{registeredMessage}</span>
                  </div>
                )}

                <div>
                  <label
                    htmlFor="login-email"
                    className="block text-[14px] font-medium text-[#151515]"
                  >
                    Email address
                  </label>
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="analyst@company.com"
                    className="mt-1.5 h-11 w-full rounded-lg border border-[#D4D4D8] bg-white px-3.5 text-[15px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#151515] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="login-password"
                    className="block text-[14px] font-medium text-[#151515]"
                  >
                    Password
                  </label>
                  <div className="relative mt-1.5">
                    <input
                      id="login-password"
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="h-11 w-full rounded-lg border border-[#D4D4D8] bg-white pr-11 pl-3.5 text-[15px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#151515] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/20"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      className="absolute inset-y-0 right-3 flex items-center rounded-md px-1 text-[#646567] hover:text-[#151515] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                      aria-label={showPassword ? "Hide password" : "Show password"}
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" strokeWidth={1.75} />
                      ) : (
                        <Eye className="h-4 w-4" strokeWidth={1.75} />
                      )}
                    </button>
                  </div>
                </div>

                {error && (
                  <div className="flex items-start gap-2.5 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-3 text-[14px] text-rose-700">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                    <span>{error}</span>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="btn-prisma-primary inline-flex h-10 w-full items-center justify-center gap-2 rounded-md px-5 text-[14px]"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                      <span>Signing in...</span>
                    </>
                  ) : (
                    <>
                      <span>Sign In</span>
                      <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
                    </>
                  )}
                </button>

                <OAuthButtons onError={setError} />

                <p className="pt-1 text-center text-[14px] text-[#646567]">
                  Need an account?{" "}
                  <Link
                    to="/register"
                    className="font-medium text-[#151515] underline decoration-[#00BBCB] decoration-2 underline-offset-4 hover:text-[#3A3B3C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                  >
                    Create analyst account
                  </Link>
                </p>
              </form>
            </div>
          </div>
        </main>
      </div>
      <Footer />
    </div>
  );
}
