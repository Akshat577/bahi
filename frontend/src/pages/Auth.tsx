import { CheckCircle2, MailCheck, XCircle } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import Logo from "../components/Logo";
import { Button, ErrorNote, Field, Input, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useFetch } from "../lib/hooks";
import type { User } from "../lib/types";

interface Options { google_client_id: string | null; email: boolean; password_min: number; demo: boolean }
type GoogleResult = { access_token: string; user: User } | { signup: { email: string; name: string } };

const loadOptions = () => api<Options>("/auth/options");

/** Reads the one-time token from the address and removes it, so it doesn't linger in history or get shared. */
function useLinkToken() {
  const [params] = useSearchParams();
  const [token] = useState(() => params.get("token") ?? "");
  useEffect(() => {
    if (token) window.history.replaceState(null, "", window.location.pathname);
  }, [token]);
  return token;
}

function AuthShell({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col justify-center px-6 py-12 sm:px-12">
        <div className="mx-auto w-full max-w-sm">
          <Logo />
          <h1 className="mt-8 text-2xl font-semibold text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
          {children}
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

// --- Sign in with Google (Google Identity Services) ---

interface Gsi {
  accounts: { id: {
    initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void;
    renderButton: (el: HTMLElement, o: Record<string, unknown>) => void;
  } };
}
let gsiScript: Promise<Gsi> | null = null;
function loadGsi(): Promise<Gsi> {
  gsiScript ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = () => resolve((window as unknown as { google: Gsi }).google);
    s.onerror = () => { gsiScript = null; reject(new Error("Couldn't load Google sign-in. Check your connection.")); };
    document.head.appendChild(s);
  });
  return gsiScript;
}

function GoogleButton({ clientId, text, onCredential, onError }: {
  clientId: string; text: "signin_with" | "signup_with"; onCredential: (c: string) => void; onError: (m: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const handler = useRef(onCredential);
  useEffect(() => { handler.current = onCredential; });
  useEffect(() => {
    let live = true;
    loadGsi()
      .then((g) => {
        if (!live || !ref.current) return;
        g.accounts.id.initialize({ client_id: clientId, callback: (r) => handler.current(r.credential) });
        g.accounts.id.renderButton(ref.current, { theme: "outline", size: "large", text, shape: "rectangular", width: ref.current.offsetWidth || 320 });
      })
      .catch((e: Error) => live && onError(e.message));
    return () => { live = false; };
  }, [clientId, text, onError]);
  return <div ref={ref} className="flex min-h-10 w-full justify-center" />;
}

function Divider() {
  return (
    <div className="my-5 flex items-center gap-3 text-xs text-slate-400">
      <span className="h-px flex-1 bg-slate-200" /> or <span className="h-px flex-1 bg-slate-200" />
    </div>
  );
}

// --- login and sign-up ---

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { user, login, register, signInWithToken } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/app";
  const { data: options } = useFetch(loadOptions);
  const [form, setForm] = useState({ name: "", business_name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A new Google user: we have their Google credential and need a business name to create the account.
  const [pending, setPending] = useState<{ credential: string; email: string; name: string } | null>(null);
  const [businessName, setBusinessName] = useState("");

  if (user) return <Navigate to={from} replace />;

  const isLogin = mode === "login";
  const min = options?.password_min ?? 8;
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      if (isLogin) await login(form.email, form.password);
      else await register(form);
      navigate(isLogin ? from : "/app/settings?welcome=1", { replace: true });
    });
  };

  const google = (credential: string, business_name?: string) =>
    run(async () => {
      const res = await api<GoogleResult>("/auth/google", { body: { credential, business_name: business_name || null } });
      if ("signup" in res) {
        setPending({ credential, ...res.signup });
        setBusinessName(form.business_name);
        return;
      }
      await signInWithToken(res.access_token);
      navigate(business_name ? "/app/settings?welcome=1" : from, { replace: true });
    });

  if (pending) {
    return (
      <AuthShell title="One more thing" subtitle={<>Creating a Bahi account for <b>{pending.email}</b>.</>}>
        <form className="mt-8 space-y-4" onSubmit={(e) => { e.preventDefault(); google(pending.credential, businessName); }}>
          <Field label="Business name"><Input required autoFocus value={businessName} onChange={(e) => setBusinessName(e.target.value)} autoComplete="organization" /></Field>
          <ErrorNote message={error} />
          <Button type="submit" loading={busy} className="w-full py-2.5" disabled={!businessName.trim()}>Create account</Button>
          <button type="button" className="w-full text-sm text-slate-500 hover:text-slate-800" onClick={() => { setPending(null); setError(null); }}>Back</button>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title={isLogin ? "Welcome back" : "Create your free account"}
      subtitle={isLogin ? "Log in to manage your billing and accounts." : "Start billing in under a minute. No card needed."}
    >
      {options?.google_client_id && (
        <div className="mt-8">
          <GoogleButton clientId={options.google_client_id} text={isLogin ? "signin_with" : "signup_with"} onCredential={(c) => google(c)} onError={setError} />
          <Divider />
        </div>
      )}
      <form onSubmit={submit} className={`${options?.google_client_id ? "" : "mt-8 "}space-y-4`}>
        {!isLogin && (
          <>
            <Field label="Your name"><Input required value={form.name} onChange={set("name")} autoComplete="name" /></Field>
            <Field label="Business name"><Input required value={form.business_name} onChange={set("business_name")} autoComplete="organization" /></Field>
          </>
        )}
        <Field label="Email"><Input required type="email" value={form.email} onChange={set("email")} autoComplete="email" /></Field>
        <div>
          <Field label="Password" hint={isLogin ? undefined : `At least ${min} characters`}>
            <Input required type="password" minLength={isLogin ? undefined : min} value={form.password} onChange={set("password")} autoComplete={isLogin ? "current-password" : "new-password"} />
          </Field>
          {isLogin && (
            <Link to="/forgot-password" state={{ email: form.email }} className="mt-1.5 block text-right text-xs font-medium text-brand-700 hover:underline">Forgot password?</Link>
          )}
        </div>
        <ErrorNote message={error} />
        <Button type="submit" loading={busy} className="w-full py-2.5">{isLogin ? "Log in" : "Create account"}</Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">
        {isLogin ? "New here? " : "Already have an account? "}
        <Link to={isLogin ? "/register" : "/login"} className="font-medium text-brand-700 hover:underline">
          {isLogin ? "Create an account" : "Log in"}
        </Link>
      </p>
      {isLogin && options?.demo && (
        <p className="mt-3 rounded-lg bg-slate-100 px-3 py-2 text-center text-xs text-slate-500">
          Demo: <span className="font-mono">demo@bahi.app</span> / <span className="font-mono">demo1234</span>
        </p>
      )}
    </AuthShell>
  );
}

// --- forgot and reset password ---

export function ForgotPassword() {
  const initial = (useLocation().state as { email?: string } | null)?.email ?? "";
  const [email, setEmail] = useState(initial);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/forgot", { body: { email } });
      setSent(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (sent) {
    return (
      <AuthShell title="Check your email">
        <div className="mt-6 flex gap-3 rounded-lg bg-brand-50 p-4 text-sm text-brand-900">
          <MailCheck className="size-5 shrink-0" />
          <p>If <b>{email}</b> has a Bahi account, a link to set a new password is on its way. It works once, for 30 minutes. Check spam if it doesn't arrive in a few minutes.</p>
        </div>
        <p className="mt-6 text-center text-sm"><Link to="/login" className="font-medium text-brand-700 hover:underline">Back to log in</Link></p>
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Forgot your password?" subtitle="Enter your email and we'll send you a link to choose a new one.">
      <form onSubmit={submit} className="mt-8 space-y-4">
        <Field label="Email"><Input required autoFocus type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></Field>
        <ErrorNote message={error} />
        <Button type="submit" loading={busy} className="w-full py-2.5">Send reset link</Button>
      </form>
      <p className="mt-6 text-center text-sm"><Link to="/login" className="font-medium text-brand-700 hover:underline">Back to log in</Link></p>
    </AuthShell>
  );
}

export function ResetPassword() {
  const token = useLinkToken();
  const { signInWithToken } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ password: "", confirm: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (form.password !== form.confirm) return setError("The two passwords don't match");
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ access_token: string }>("/auth/reset", { body: { token, new_password: form.password } });
      await signInWithToken(res.access_token);
      navigate("/app", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <AuthShell title="This link is incomplete" subtitle="Open the link from the email again, or ask for a new one.">
        <p className="mt-6 text-sm"><Link to="/forgot-password" className="font-medium text-brand-700 hover:underline">Send a new link</Link></p>
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Choose a new password" subtitle="You'll be logged out everywhere else.">
      <form onSubmit={submit} className="mt-8 space-y-4">
        <Field label="New password" hint="At least 8 characters">
          <Input required autoFocus type="password" minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
        </Field>
        <Field label="Repeat it"><Input required type="password" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} autoComplete="new-password" /></Field>
        <ErrorNote message={error} />
        {error?.includes("expired") && <p className="text-sm"><Link to="/forgot-password" className="font-medium text-brand-700 hover:underline">Send a new link</Link></p>}
        <Button type="submit" loading={busy} className="w-full py-2.5">Set password and log in</Button>
      </form>
    </AuthShell>
  );
}

// --- email verification ---

export function VerifyEmail() {
  const token = useLinkToken();
  const { user, refresh } = useAuth();
  const [state, setState] = useState<{ ok: boolean; message: string } | null>(null);

  useEffect(() => {
    if (!token) return setState({ ok: false, message: "This link is incomplete. Open it from the email again." });
    api<{ email: string }>("/auth/verify-email", { body: { token } })
      .then((r) => {
        setState({ ok: true, message: `${r.email} is confirmed. Thanks!` });
        refresh().catch(() => undefined);
      })
      .catch((e: Error) => setState({ ok: false, message: e.message }));
  }, [token, refresh]);

  return (
    <AuthShell title="Email confirmation">
      {!state ? <Spinner label="Confirming…" /> : (
        <div className={`mt-6 flex gap-3 rounded-lg p-4 text-sm ${state.ok ? "bg-emerald-50 text-emerald-900" : "bg-red-50 text-red-800"}`}>
          {state.ok ? <CheckCircle2 className="size-5 shrink-0" /> : <XCircle className="size-5 shrink-0" />}
          <p>{state.message}{!state.ok && user && " You can send a new link from the banner inside the app."}</p>
        </div>
      )}
      <p className="mt-6 text-center text-sm">
        <Link to={user ? "/app" : "/login"} className="font-medium text-brand-700 hover:underline">{user ? "Go to Bahi" : "Log in"}</Link>
      </p>
    </AuthShell>
  );
}
