import { ShieldOff } from "lucide-react";
import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Layout from "./components/Layout";
import Accounts from "./pages/Accounts";
import AuditLog from "./pages/AuditLog";
import Gst from "./pages/Gst";
import Banking from "./pages/Banking";
import Team from "./pages/Team";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import type { Area } from "./lib/types";
import { AuthPage } from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import Expenses from "./pages/Expenses";
import InvoiceForm from "./pages/InvoiceForm";
import InvoiceList from "./pages/InvoiceList";
import InvoiceView from "./pages/InvoiceView";
import Items from "./pages/Items";
import Landing from "./pages/Landing";
import Parties from "./pages/Parties";
import PartyDetail from "./pages/PartyDetail";
import Payments from "./pages/Payments";
import Reports from "./pages/Reports";
import SettingsPage from "./pages/Settings";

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

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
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
        <Route path="audit" element={<RequireArea area="audit"><AuditLog /></RequireArea>} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="team" element={<RequireArea area="team"><Team /></RequireArea>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
