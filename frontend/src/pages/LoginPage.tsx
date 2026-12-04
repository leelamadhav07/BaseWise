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

  const [email, setEmail] = useState(routeState?.registeredEmail ?? "");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
    <div className="grid min-h-screen lg:grid-cols-12">
      <AuthShowcasePanel />

      <main className="flex flex-col justify-center bg-[#F6F7F9] px-4 py-10 sm:px-8 lg:col-span-7 lg:px-14">
        <div className="mx-auto w-full max-w-[460px]">
          <Link
            to="/"
            className="mb-6 inline-flex items-center gap-1.5 rounded-md text-[14px] font-medium text-slate-600 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
            <span>Back to BaseWise</span>
          </Link>

          <div className="surface-elevated rounded-2xl p-8 sm:p-10">
            <div>
              <h1 className="type-workbench-title text-[#0F172A]">Sign in to your workbench</h1>
              <p className="mt-1.5 text-[15px] leading-[1.6] text-slate-600">
                Enter your credentials to inspect schemas and run guardrailed SQL.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="mt-7 space-y-5">
              {registeredMessage && !error && (
                <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-[14px] text-emerald-800">
                  <CheckCircle2
                    className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600"
                    strokeWidth={1.75}
                  />
                  <span>{registeredMessage}</span>
                </div>
              )}

              <div>
                <label
                  htmlFor="login-email"
                  className="block text-[15px] font-medium text-[#0F172A]"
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
                  className="mt-2 h-12 w-full rounded-xl border border-slate-200 bg-white px-4 text-[15px] text-[#0F172A] placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/25"
                />
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="block text-[15px] font-medium text-[#0F172A]"
                >
                  Password
                </label>
                <div className="relative mt-2">
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="h-12 w-full rounded-xl border border-slate-200 bg-white pr-11 pl-4 text-[15px] text-[#0F172A] placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/25"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute inset-y-0 right-3 flex items-center rounded-md px-1 text-slate-400 hover:text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30"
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
                <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-[14px] text-rose-700">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={isSubmitting}
                className="btn-obsidian btn-shimmer inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl px-5 text-[15px] font-semibold"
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

              <p className="pt-1 text-center text-[14px] text-slate-600">
                Need an account?{" "}
                <Link
                  to="/register"
                  className="font-semibold text-indigo-600 hover:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30"
                >
                  Create analyst account
                </Link>
              </p>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
