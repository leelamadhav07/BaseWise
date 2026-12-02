import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, Check, Loader2, UserPlus } from "lucide-react";
import { ApiError } from "../api/client";
import { BrandMark } from "../components/BrandMark";
import { useAuth } from "../context/AuthContext";

export function RegisterPage() {
  const { register, login } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const policyChecks = [
    { label: "At least 8 characters", ok: password.length >= 8 },
    { label: "One uppercase letter", ok: /[A-Z]/.test(password) },
    { label: "One lowercase letter", ok: /[a-z]/.test(password) },
    { label: "One numeric digit", ok: /\d/.test(password) },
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
      await login({ email: cleanEmail, password });
      navigate("/", { replace: true });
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
    <div className="flex min-h-screen flex-col justify-center bg-[#F8FAFC] px-4 py-12">
      <div className="mx-auto w-full max-w-md overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-sm">
        <div className="border-b border-[#1E293B] bg-[#0F172A] px-6 py-5 text-white">
          <div className="flex items-center gap-3">
            <BrandMark className="h-8 w-8" />
            <div>
              <h1 className="text-base font-semibold tracking-tight">Create BaseWise Account</h1>
              <p className="text-xs text-slate-400">
                Isolated query history and schema workspace access
              </p>
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-6">
          <div>
            <label htmlFor="reg-name" className="block text-xs font-semibold text-slate-700">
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
              className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0EA5E9] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]/30"
            />
          </div>

          <div>
            <label htmlFor="reg-email" className="block text-xs font-semibold text-slate-700">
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
              className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0EA5E9] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]/30"
            />
          </div>

          <div>
            <label htmlFor="reg-password" className="block text-xs font-semibold text-slate-700">
              Password
            </label>
            <input
              id="reg-password"
              type="password"
              required
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0EA5E9] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9]/30"
            />

            <div className="mt-2 grid grid-cols-2 gap-1.5 rounded-md border border-[#E2E8F0] bg-slate-50 p-2.5">
              {policyChecks.map((rule) => (
                <div
                  key={rule.label}
                  className={`flex items-center gap-1.5 text-[11px] ${
                    rule.ok ? "font-medium text-emerald-700" : "text-slate-500"
                  }`}
                >
                  <Check
                    className={`h-3 w-3 shrink-0 ${
                      rule.ok ? "text-emerald-600" : "text-slate-300"
                    }`}
                    strokeWidth={2}
                  />
                  <span>{rule.label}</span>
                </div>
              ))}
            </div>
          </div>

          {error && (
            <div className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#0284C7] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#0369A1] focus:outline-none focus:ring-2 focus:ring-[#0EA5E9] disabled:opacity-50"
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

          <p className="pt-1 text-center text-xs text-slate-500">
            Already registered?{" "}
            <Link to="/login" className="font-semibold text-[#0284C7] hover:text-[#0369A1]">
              Sign in
            </Link>
          </p>
        </form>
      </div>
    </div>
  );
}
