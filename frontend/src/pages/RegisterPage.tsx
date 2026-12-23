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
import { Footer } from "../components/Footer";
import { OAuthButtons } from "../components/OAuthButtons";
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
                  Create your BaseWise account
                </h1>
                <p className="mt-1.5 text-[15px] leading-[1.6] text-[#646567]">
                  Provision an isolated SQL workspace and per-user query history log.
                </p>
              </div>

              <form onSubmit={handleSubmit} className="mt-7 space-y-5">
                <div>
                  <label
                    htmlFor="reg-name"
                    className="block text-[14px] font-medium text-[#151515]"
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
                    className="mt-1.5 h-11 w-full rounded-lg border border-[#D4D4D8] bg-white px-3.5 text-[15px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#151515] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="reg-email"
                    className="block text-[14px] font-medium text-[#151515]"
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
                    className="mt-1.5 h-11 w-full rounded-lg border border-[#D4D4D8] bg-white px-3.5 text-[15px] text-[#151515] placeholder:text-[#646567]/60 focus:border-[#151515] focus:outline-none focus:ring-2 focus:ring-[#00BBCB]/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="reg-password"
                    className="block text-[14px] font-medium text-[#151515]"
                  >
                    Password
                  </label>
                  <div className="relative mt-1.5">
                    <input
                      id="reg-password"
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="new-password"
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

                  {/* Live Interactive Password Rule Pills */}
                  <div className="mt-3 flex flex-wrap gap-2">
                    {policyChecks.map((rule) => (
                      <span
                        key={rule.label}
                        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] font-medium transition-colors ${
                          rule.ok
                            ? "border-[#00BBCB]/40 bg-[#F4F7F7] text-[#151515]"
                            : "border-[#E5E5E5] bg-white text-[#646567]"
                        }`}
                      >
                        <Check
                          className={`h-3 w-3 shrink-0 ${
                            rule.ok ? "text-[#00BBCB]" : "text-[#DBDBDB]"
                          }`}
                          strokeWidth={2.25}
                        />
                        <span>{rule.label}</span>
                      </span>
                    ))}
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
                      <span>Creating account...</span>
                    </>
                  ) : (
                    <>
                      <UserPlus className="h-4 w-4" strokeWidth={1.75} />
                      <span>Create Account</span>
                    </>
                  )}
                </button>

                <OAuthButtons onError={setError} />

                <p className="pt-1 text-center text-[14px] text-[#646567]">
                  Already registered?{" "}
                  <Link
                    to="/login"
                    className="font-medium text-[#151515] underline decoration-[#00BBCB] decoration-2 underline-offset-4 hover:text-[#3A3B3C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00BBCB]/30"
                  >
                    Sign in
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
