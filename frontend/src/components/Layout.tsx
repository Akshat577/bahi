import {
  BarChart3, FileText, History, LayoutDashboard, LogOut, Menu, Package, Plus, Receipt, Settings, ShoppingCart, Users, Wallet, X, ClipboardList,
} from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import Logo from "./Logo";
import { cx } from "./ui";

const NAV = [
  { to: "/app", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/app/parties", label: "Parties", icon: Users },
  { to: "/app/items", label: "Items", icon: Package },
  { to: "/app/sales", label: "Sale Invoices", icon: FileText },
  { to: "/app/estimates", label: "Estimates", icon: ClipboardList },
  { to: "/app/purchases", label: "Purchase Bills", icon: ShoppingCart },
  { to: "/app/payments", label: "Payments", icon: Wallet },
  { to: "/app/expenses", label: "Expenses", icon: Receipt },
  { to: "/app/reports", label: "Reports", icon: BarChart3 },
  { to: "/app/audit", label: "Audit Log", icon: History },
  { to: "/app/settings", label: "Settings", icon: Settings },
];

export default function Layout() {
  const { user, business, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();

  const sidebar = (
    <nav className="flex h-full flex-col bg-slate-900 text-slate-300">
      <div className="flex h-16 items-center justify-between px-5">
        <Logo to="/app" light />
        <button className="lg:hidden text-slate-400" onClick={() => setOpen(false)} aria-label="Close menu">
          <X className="size-5" />
        </button>
      </div>
      <div className="mx-3 mb-3 rounded-lg bg-slate-800/70 px-3 py-2.5">
        <p className="truncate text-sm font-medium text-white">{business?.name}</p>
        <p className="truncate text-xs text-slate-400">{business?.gstin ? `GSTIN ${business.gstin}` : "GSTIN not set"}</p>
      </div>
      <div className="flex-1 space-y-0.5 overflow-y-auto px-3">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              cx(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                isActive ? "bg-brand-700 text-white" : "hover:bg-slate-800 hover:text-white",
              )
            }
          >
            <Icon className="size-4.5" />
            {label}
          </NavLink>
        ))}
      </div>
      <div className="border-t border-slate-800 p-3">
        <div className="flex items-center justify-between gap-2 px-2">
          <div className="min-w-0">
            <p className="truncate text-sm text-white">{user?.name}</p>
            <p className="truncate text-xs text-slate-400">{user?.email}</p>
          </div>
          <button onClick={logout} className="rounded-md p-2 text-slate-400 hover:bg-slate-800 hover:text-white" title="Log out" aria-label="Log out">
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </nav>
  );

  const isForm = /\/(new|edit)$/.test(pathname);

  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="no-print fixed inset-y-0 left-0 z-40 hidden w-60 lg:block">{sidebar}</aside>
      {open && (
        <div className="no-print fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64">{sidebar}</aside>
        </div>
      )}
      <header className="no-print sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur lg:px-8">
        <button className="lg:hidden text-slate-600" onClick={() => setOpen(true)} aria-label="Open menu">
          <Menu className="size-5" />
        </button>
        <div className="flex-1" />
        {!isForm && (
          <>
            <Link to="/app/purchases/new" className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-slate-300 px-3.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <Plus className="size-4" /> Add Purchase
            </Link>
            <Link to="/app/sales/new" className="inline-flex items-center gap-1.5 rounded-full bg-brand-700 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-brand-800">
              <Plus className="size-4" /> Add Sale
            </Link>
          </>
        )}
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 lg:px-8">
        <Outlet />
      </main>
    </div>
  );
}
