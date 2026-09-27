import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import Logo from "../components/Logo";
import { Button, ErrorNote, Field, Input } from "../components/ui";
import { useAuth } from "../lib/auth";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/app";
  const [form, setForm] = useState({ name: "", business_name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={from} replace />;

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(form.email, form.password);
      else await register(form);
      navigate(mode === "register" ? "/app/settings?welcome=1" : from, { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const isLogin = mode === "login";
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col justify-center px-6 py-12 sm:px-12">
        <div className="mx-auto w-full max-w-sm">
          <Logo />
          <h1 className="mt-8 text-2xl font-semibold text-slate-900">{isLogin ? "Welcome back" : "Create your free account"}</h1>
          <p className="mt-1 text-sm text-slate-500">
            {isLogin ? "Log in to manage your billing and accounts." : "Start billing in under a minute. No card needed."}
          </p>
          <form onSubmit={submit} className="mt-8 space-y-4">
            {!isLogin && (
              <>
                <Field label="Your name"><Input required value={form.name} onChange={set("name")} autoComplete="name" /></Field>
                <Field label="Business name"><Input required value={form.business_name} onChange={set("business_name")} autoComplete="organization" /></Field>
              </>
            )}
            <Field label="Email"><Input required type="email" value={form.email} onChange={set("email")} autoComplete="email" /></Field>
            <Field label="Password" hint={isLogin ? undefined : "At least 6 characters"}>
              <Input required type="password" minLength={isLogin ? undefined : 6} value={form.password} onChange={set("password")} autoComplete={isLogin ? "current-password" : "new-password"} />
            </Field>
            <ErrorNote message={error} />
            <Button type="submit" loading={busy} className="w-full py-2.5">{isLogin ? "Log in" : "Create account"}</Button>
          </form>
          <p className="mt-6 text-center text-sm text-slate-500">
            {isLogin ? "New here? " : "Already have an account? "}
            <Link to={isLogin ? "/register" : "/login"} className="font-medium text-brand-700 hover:underline">
              {isLogin ? "Create an account" : "Log in"}
            </Link>
          </p>
          {isLogin && (
            <p className="mt-3 rounded-lg bg-slate-100 px-3 py-2 text-center text-xs text-slate-500">
              Demo: <span className="font-mono">demo@bahi.app</span> / <span className="font-mono">demo1234</span>
            </p>
          )}
        </div>
      </div>
      <div className="relative hidden overflow-hidden bg-brand-900 lg:block">
        <div className="absolute -right-24 -top-24 size-96 rounded-full bg-brand-700/60 blur-3xl" />
        <div className="absolute -bottom-32 -left-16 size-96 rounded-full bg-accent-500/20 blur-3xl" />
        <div className="relative flex h-full flex-col justify-center px-16 text-white">
          <p className="text-3xl font-semibold leading-snug">GST invoices, stock and payments in one place.</p>
          <ul className="mt-8 space-y-3 text-brand-100">
            {["GST-ready invoices with CGST/SGST/IGST worked out for you", "Know who owes you and whom you owe, at a glance", "Stock updates itself with every sale and purchase", "GST summary and profit & loss whenever you need them"].map((t) => (
              <li key={t} className="flex gap-3"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-accent-400" />{t}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
