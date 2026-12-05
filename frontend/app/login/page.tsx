
"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  Boxes,
  Eye,
  EyeOff,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from "lucide-react";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) return;

    setError("");
    setIsSubmitting(true);

    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
        cache: "no-store",
      });

      const body: unknown = await response.json().catch(() => null);

      if (!response.ok) {
        const detail =
          body &&
          typeof body === "object" &&
          "detail" in body &&
          typeof body.detail === "string"
            ? body.detail
            : "Unable to sign in. Please try again.";

        setError(detail);
        return;
      }

      const requestedNext = new URLSearchParams(
        window.location.search
      ).get("next");

      let destination = "/";

      if (
        requestedNext?.startsWith("/") &&
        !requestedNext.startsWith("//")
      ) {
        const candidate = new URL(requestedNext, window.location.origin);

        if (
          candidate.origin === window.location.origin &&
          candidate.pathname !== "/login"
        ) {
          destination =
            candidate.pathname + candidate.search + candidate.hash;
        }
      }

      setEmail("");
      setPassword("");
      router.replace(destination);
      router.refresh();
    } catch {
      setError("Unable to connect. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#F5F7FA] px-4 py-10">
      <section className="w-full max-w-md">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-[#0F2740] text-white shadow-lg">
            <Boxes size={34} aria-hidden="true" />
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-[#0F2740]">
            Inventra
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Inventory Intelligence
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-7 shadow-xl shadow-slate-200/60 sm:p-9">
          <div className="mb-7">
            <h2 className="text-xl font-semibold text-[#0F2740]">
              Welcome back
            </h2>
            <p className="mt-2 text-sm leading-6 text-slate-500">
              Sign in to access your Inventra workspace.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label htmlFor="email" className="mb-2 block text-sm font-medium text-slate-700">
                Email address
              </label>
              <div className="relative">
                <Mail
                  size={18}
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
                />
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  autoFocus
                  required
                  maxLength={254}
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="Enter your email address"
                  disabled={isSubmitting}
                  className="w-full rounded-xl border border-slate-300 bg-white py-3 pl-11 pr-4 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-[#0F9488] focus:ring-4 focus:ring-teal-500/10 disabled:bg-slate-50"
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="mb-2 block text-sm font-medium text-slate-700">
                Password
              </label>
              <div className="relative">
                <LockKeyhole
                  size={18}
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
                />
                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  maxLength={1024}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Enter your password"
                  disabled={isSubmitting}
                  className="w-full rounded-xl border border-slate-300 bg-white py-3 pl-11 pr-12 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-[#0F9488] focus:ring-4 focus:ring-teal-500/10 disabled:bg-slate-50"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((current) => !current)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 transition hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-[#0F9488]"
                >
                  {showPassword ? (
                    <EyeOff size={18} aria-hidden="true" />
                  ) : (
                    <Eye size={18} aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            {error && (
              <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting || !email.trim() || !password}
              className="flex w-full items-center justify-center rounded-xl bg-[#0F2740] px-4 py-3 text-sm font-semibold text-white shadow-md transition hover:bg-[#173A59] focus:outline-none focus:ring-4 focus:ring-[#0F9488]/20 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting ? "Signing in..." : "Sign in to Inventra"}
            </button>
          </form>

          <div className="mt-7 flex items-start gap-3 rounded-xl bg-[#F5F7FA] p-4">
            <ShieldCheck size={19} aria-hidden="true" className="mt-0.5 shrink-0 text-[#0F9488]" />
            <p className="text-xs leading-5 text-slate-600">
              Protected workspace. Access is restricted to authorized users.
            </p>
          </div>
        </div>

        <p className="mt-6 text-center text-xs text-slate-400">
          Inventra · Inventory Intelligence
        </p>
      </section>
    </main>
  );
}
