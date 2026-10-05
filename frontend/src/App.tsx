import { ShieldOff } from "lucide-react";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import type { Area } from "./lib/types";
import Landing from "./pages/Landing";

// Each page's code is downloaded when it's first opened, so the landing page and login load fast.
const Accounts = lazy(() => import("./pages/Accounts"));
const AuditLog = lazy(() => import("./pages/AuditLog"));
const Gst = lazy(() => import("./pages/Gst"));
const Banking = lazy(() => import("./pages/Banking"));
const Team = lazy(() => import("./pages/Team"));
const Tally = lazy(() => import("./pages/Tally"));
const Clients = lazy(() => import("./pages/Clients"));
const AuthPage = lazy(() => import("./pages/Auth").then((m) => ({ default: m.AuthPage })));
const ForgotPassword = lazy(() => import("./pages/Auth").then((m) => ({ default: m.ForgotPassword })));
const ResetPassword = lazy(() => import("./pages/Auth").then((m) => ({ default: m.ResetPassword })));
const VerifyEmail = lazy(() => import("./pages/Auth").then((m) => ({ default: m.VerifyEmail })));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Expenses = lazy(() => import("./pages/Expenses"));
const InvoiceForm = lazy(() => import("./pages/InvoiceForm"));
const InvoiceList = lazy(() => import("./pages/InvoiceList"));
const InvoiceView = lazy(() => import("./pages/InvoiceView"));
const Items = lazy(() => import("./pages/Items"));
const Parties = lazy(() => import("./pages/Parties"));
const PartyDetail = lazy(() => import("./pages/PartyDetail"));
const Payments = lazy(() => import("./pages/Payments"));
const Reports = lazy(() => import("./pages/Reports"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const InvoiceFormatPage = lazy(() => import("./pages/InvoiceFormat"));

/** Pages a role can't use show a clear message rather than a page of failed requests. */
function RequireArea({ area, children }: { area: Area; children: ReactNode }) {
  const { can, me } = useAuth();
  if (can(area)) return children;
  return (
    <div className="mx-auto max-w-md py-20 text-center">
      <ShieldOff className="mx-auto size-10 text-slate-300" />
      <h1 className="mt-4 text-lg font-semibold text-slate-900">You don't have access to this page</h1>
      <p className="mt-1 text-sm text-slate-500">Your role here is {me?.role_label}. Ask the business owner if you need access.</p>
    </div>
  );
}

/** The Clients page is only for chartered accountants (the server refuses everyone else too). */
function RequireCa({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  if (me?.businesses.some((b) => b.role === "ca")) return children;
  return (
    <div className="mx-auto max-w-md py-20 text-center">
      <ShieldOff className="mx-auto size-10 text-slate-300" />
      <h1 className="mt-4 text-lg font-semibold text-slate-900">This page is for chartered accountants</h1>
      <p className="mt-1 text-sm text-slate-500">It lists the client businesses where you are the CA. Business owners add their CA from Team.</p>
    </div>
  );
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

export default function App() {
  return (
    <Suspense fallback={<Spinner />}>
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/app" element={<RequireAuth><Layout /></RequireAuth>}>
        <Route index element={<Dashboard />} />
        <Route path="parties" element={<Parties />} />
        <Route path="parties/:id" element={<PartyDetail />} />
        <Route path="items" element={<Items />} />
        <Route path="sales" element={<InvoiceList type="sale" />} />
        <Route path="sales/new" element={<InvoiceForm type="sale" />} />
        <Route path="credit-notes" element={<InvoiceList type="credit_note" />} />
        <Route path="credit-notes/new" element={<InvoiceForm type="credit_note" />} />
        <Route path="debit-notes" element={<InvoiceList type="debit_note" />} />
        <Route path="debit-notes/new" element={<InvoiceForm type="debit_note" />} />
        <Route path="estimates" element={<InvoiceList type="estimate" />} />
        <Route path="estimates/new" element={<InvoiceForm type="estimate" />} />
        <Route path="purchases" element={<InvoiceList type="purchase" />} />
        <Route path="purchases/new" element={<InvoiceForm type="purchase" />} />
        <Route path="invoices/:id" element={<InvoiceView />} />
        <Route path="invoices/:id/edit" element={<InvoiceForm />} />
        <Route path="payments" element={<Payments />} />
        <Route path="expenses" element={<Expenses />} />
        <Route path="accounts" element={<RequireArea area="accounting"><Accounts /></RequireArea>} />
        <Route path="banking" element={<RequireArea area="banking"><Banking /></RequireArea>} />
        <Route path="gst" element={<RequireArea area="gst"><Gst /></RequireArea>} />
        <Route path="reports" element={<RequireArea area="reports"><Reports /></RequireArea>} />
        <Route path="tally" element={<RequireArea area="reports"><Tally /></RequireArea>} />
        <Route path="clients" element={<RequireCa><Clients /></RequireCa>} />
        <Route path="audit" element={<RequireArea area="audit"><AuditLog /></RequireArea>} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="settings/invoice-format" element={<InvoiceFormatPage />} />
        <Route path="team" element={<RequireArea area="team"><Team /></RequireArea>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}
