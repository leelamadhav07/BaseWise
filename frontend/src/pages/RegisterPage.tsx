import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  Check,
  Eye,
  EyeOff,
  Loader2,
  UserPlus,
} from "lucide-react";
import { ApiError } from "../api/client";
import { AuthShowcasePanel } from "../components/AuthShowcasePanel";
import { useAuth } from "../context/AuthContext";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const policyChecks = [
    { label: "8+ chars", ok: password.length >= 8 },
    { label: "Uppercase", ok: /[A-Z]/.test(password) },
    { label: "Lowercase", ok: /[a-z]/.test(password) },
    { label: "Number", ok: /\d/.test(password) },
  ];
  const policyValid = policyChecks.every((c) => c.ok);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!policyValid) {
      setError("Password does not meet all security policy requirements.");
      return;
    }

    setIsSubmitting(true);
    try {
      const cleanEmail = email.trim().toLowerCase();
      await register({
        email: cleanEmail,
        full_name: fullName.trim(),
        password,
      });
      navigate("/login", {
        replace: true,
        state: {
          registeredEmail: cleanEmail,
          registeredMessage: "Account created. Sign in to launch your workbench.",
        },
      });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429 && err.retryAfter) {
          setError(`${err.message} Retry after ${err.retryAfter}s.`);
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to register account.");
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
              <h1 className="type-workbench-title text-[#0F172A]">Create your BaseWise account</h1>
              <p className="mt-1.5 text-[15px] leading-[1.6] text-slate-600">
                Provision an isolated SQL workspace and per-user query history log.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="mt-7 space-y-5">
              <div>
                <label
                  htmlFor="reg-name"
                  className="block text-[15px] font-medium text-[#0F172A]"
                >
                  Full name
                </label>
                <input
                  id="reg-name"
                  type="text"
                  required
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Leela Madhav"
                  className="mt-2 h-12 w-full rounded-xl border border-slate-200 bg-white px-4 text-[15px] text-[#0F172A] placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/25"
                />
              </div>

              <div>
                <label
                  htmlFor="reg-email"
                  className="block text-[15px] font-medium text-[#0F172A]"
                >
                  Email address
                </label>
                <input
                  id="reg-email"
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
                  htmlFor="reg-password"
                  className="block text-[15px] font-medium text-[#0F172A]"
                >
                  Password
                </label>
                <div className="relative mt-2">
                  <input
                    id="reg-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="new-password"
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

                {/* Live Interactive Password Rule Pills */}
                <div className="mt-3 flex flex-wrap gap-2">
                  {policyChecks.map((rule) => (
                    <span
                      key={rule.label}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] font-medium transition-colors ${
                        rule.ok
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-slate-200 bg-slate-50 text-slate-500"
                      }`}
                    >
                      <Check
                        className={`h-3 w-3 shrink-0 ${
                          rule.ok ? "text-emerald-600" : "text-slate-300"
                        }`}
                        strokeWidth={2.25}
                      />
                      <span>{rule.label}</span>
                    </span>
                  ))}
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
                    <span>Creating account...</span>
                  </>
                ) : (
                  <>
                    <UserPlus className="h-4 w-4" strokeWidth={1.75} />
                    <span>Create Account</span>
                  </>
                )}
              </button>

              <p className="pt-1 text-center text-[14px] text-slate-600">
                Already registered?{" "}
                <Link
                  to="/login"
                  className="font-semibold text-indigo-600 hover:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/30"
                >
                  Sign in
                </Link>
              </p>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
