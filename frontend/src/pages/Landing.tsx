import {
  ArrowRight, BarChart3, Boxes, Check, FileText, IndianRupee, MessageCircle, Receipt, ShieldCheck, Smartphone, Users,
} from "lucide-react";
import { Link } from "react-router-dom";
import Logo from "../components/Logo";
import { useAuth } from "../lib/auth";

const FEATURES = [
  { icon: FileText, title: "GST invoicing", text: "Create professional GST invoices in seconds. CGST, SGST and IGST are split automatically based on place of supply." },
  { icon: Boxes, title: "Inventory tracking", text: "Stock goes down with every sale and up with every purchase. Get alerts before you run out." },
  { icon: Users, title: "Party ledger", text: "See exactly who owes you and whom you owe, with a running statement for every customer and supplier." },
  { icon: IndianRupee, title: "Payments in & out", text: "Record cash, UPI, bank and cheque payments against invoices and track what's still pending." },
  { icon: Receipt, title: "Expenses", text: "Log rent, salary, electricity and more so your profit numbers reflect reality." },
  { icon: BarChart3, title: "Reports", text: "GST summary by tax rate, profit & loss and stock value. Export any report to Excel-ready CSV." },
];

const STEPS = [
  { n: "1", title: "Add your business", text: "Enter your GSTIN, address and bank details once. They appear on every invoice." },
  { n: "2", title: "Add parties & items", text: "Save customers, suppliers and products with HSN codes and GST rates." },
  { n: "3", title: "Start billing", text: "Create an invoice, print it or share it on WhatsApp, and record the payment." },
];

const PLANS = [
  { name: "Free", price: "₹0", period: "forever", features: ["Unlimited invoices", "Parties & items", "Payments & expenses", "Basic reports"], cta: "Start free", highlight: false },
  { name: "Pro", price: "₹299", period: "per month", features: ["Everything in Free", "Multiple users", "E-way bill & e-invoice (soon)", "Priority support"], cta: "Try Pro free", highlight: true },
];

const FAQ = [
  { q: "Is Bahi GST compliant?", a: "Invoices carry GSTIN, HSN/SAC, place of supply and a tax breakup by CGST/SGST or IGST, as required on a tax invoice." },
  { q: "Can I use it on my phone?", a: "Yes. Bahi works in any modern browser on phone, tablet or computer." },
  { q: "Do I need accounting knowledge?", a: "No. If you can write a bill by hand, you can use Bahi. The tax and balances are worked out for you." },
  { q: "Can I share invoices with customers?", a: "Print or save any invoice as PDF, or send a summary straight to WhatsApp." },
];

function MockInvoice() {
  return (
    <div className="relative mx-auto w-full max-w-md">
      <div className="absolute -inset-4 rounded-3xl bg-gradient-to-tr from-brand-200 to-accent-400/40 blur-2xl" />
      <div className="relative rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">Tax Invoice</p>
            <p className="mt-1 font-semibold text-slate-900">Kumar Electronics</p>
            <p className="text-xs text-slate-500">GSTIN 29ABCDE1234F1Z5</p>
          </div>
          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">Paid</span>
        </div>
        <div className="mt-4 space-y-2 text-sm">
          {[["Ceiling Fan 1200mm × 2", "₹4,900"], ["LED Bulb 9W × 20", "₹2,400"], ["Installation", "₹500"]].map(([a, b]) => (
            <div key={a} className="flex justify-between border-b border-dashed border-slate-200 pb-2">
              <span className="text-slate-600">{a}</span>
              <span className="font-medium tabular-nums">{b}</span>
            </div>
          ))}
          <div className="flex justify-between text-xs text-slate-500"><span>CGST 9% + SGST 9%</span><span className="tabular-nums">₹1,404</span></div>
          <div className="flex justify-between pt-1 text-base font-semibold text-slate-900"><span>Total</span><span className="tabular-nums">₹9,204</span></div>
        </div>
        <div className="mt-4 flex gap-2">
          <span className="flex-1 rounded-lg bg-brand-700 py-2 text-center text-xs font-medium text-white">Print</span>
          <span className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-600 py-2 text-xs font-medium text-white"><MessageCircle className="size-3.5" /> WhatsApp</span>
        </div>
      </div>
    </div>
  );
}

export default function Landing() {
  const { user } = useAuth();
  const primary = user ? { to: "/app", label: "Open dashboard" } : { to: "/register", label: "Start billing free" };

  return (
    <div className="bg-white">
      <header className="sticky top-0 z-40 border-b border-slate-200/70 bg-white/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm text-slate-600 md:flex">
            <a href="#features" className="hover:text-slate-900">Features</a>
            <a href="#how" className="hover:text-slate-900">How it works</a>
            <a href="#pricing" className="hover:text-slate-900">Pricing</a>
            <a href="#faq" className="hover:text-slate-900">FAQ</a>
          </nav>
          <div className="flex items-center gap-2">
            {!user && <Link to="/login" className="px-3 py-2 text-sm font-medium text-slate-700 hover:text-slate-900">Log in</Link>}
            <Link to={primary.to} className="rounded-full bg-brand-700 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800">
              {user ? "Dashboard" : "Sign up free"}
            </Link>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden">
        <div className="absolute inset-x-0 top-0 -z-10 h-[520px] bg-gradient-to-b from-brand-50 to-white" />
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-16 md:grid-cols-2 md:py-24">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-brand-700 ring-1 ring-brand-200">
              <ShieldCheck className="size-3.5" /> Built for Indian GST
            </span>
            <h1 className="mt-5 text-4xl font-bold leading-tight tracking-tight text-slate-900 sm:text-5xl">
              GST billing & accounting for your <span className="text-brand-700">small business</span>
            </h1>
            <p className="mt-5 text-lg text-slate-600">
              Make invoices, track stock, collect payments and file-ready GST reports. Simple enough for any shop, powerful enough to run your books.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to={primary.to} className="inline-flex items-center gap-2 rounded-full bg-brand-700 px-6 py-3 font-medium text-white shadow-lg shadow-brand-700/20 hover:bg-brand-800">
                {primary.label} <ArrowRight className="size-4" />
              </Link>
              <a href="#features" className="rounded-full border border-slate-300 bg-white px-6 py-3 font-medium text-slate-700 hover:bg-slate-50">See features</a>
            </div>
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-500">
              {["Free to start", "No card required", "Works on mobile"].map((t) => (
                <span key={t} className="flex items-center gap-1.5"><Check className="size-4 text-emerald-600" />{t}</span>
              ))}
            </div>
          </div>
          <MockInvoice />
        </div>
      </section>

      <section id="features" className="scroll-mt-16 py-20">
        <div className="mx-auto max-w-6xl px-4">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-bold tracking-tight text-slate-900">Everything you need to run your business</h2>
            <p className="mt-3 text-slate-600">Replace your bill book, stock register and khata with one app.</p>
          </div>
          <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, text }) => (
              <div key={title} className="rounded-2xl border border-slate-200 p-6 transition-shadow hover:shadow-md">
                <div className="inline-flex rounded-xl bg-brand-50 p-2.5 text-brand-700"><Icon className="size-5" /></div>
                <h3 className="mt-4 font-semibold text-slate-900">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">{text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="how" className="scroll-mt-16 bg-slate-900 py-20 text-white">
        <div className="mx-auto max-w-6xl px-4">
          <h2 className="text-center text-3xl font-bold tracking-tight">Up and running in three steps</h2>
          <div className="mt-12 grid gap-8 md:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.n} className="rounded-2xl bg-slate-800/60 p-6">
                <span className="flex size-10 items-center justify-center rounded-full bg-accent-500 font-bold text-slate-900">{s.n}</span>
                <h3 className="mt-4 text-lg font-semibold">{s.title}</h3>
                <p className="mt-2 text-sm text-slate-300">{s.text}</p>
              </div>
            ))}
          </div>
          <div className="mt-10 flex items-center justify-center gap-2 text-sm text-slate-400">
            <Smartphone className="size-4" /> Works on phone, tablet and desktop
          </div>
        </div>
      </section>

      <section id="pricing" className="scroll-mt-16 py-20">
        <div className="mx-auto max-w-4xl px-4">
          <h2 className="text-center text-3xl font-bold tracking-tight text-slate-900">Simple pricing</h2>
          <p className="mt-3 text-center text-slate-600">Start free. Upgrade when your business grows.</p>
          <div className="mt-12 grid gap-6 md:grid-cols-2">
            {PLANS.map((p) => (
              <div key={p.name} className={`rounded-2xl p-8 ${p.highlight ? "bg-brand-700 text-white shadow-xl" : "border border-slate-200"}`}>
                <h3 className="font-semibold">{p.name}</h3>
                <p className="mt-4"><span className="text-4xl font-bold">{p.price}</span> <span className={p.highlight ? "text-brand-100" : "text-slate-500"}>{p.period}</span></p>
                <ul className="mt-6 space-y-3 text-sm">
                  {p.features.map((f) => (
                    <li key={f} className="flex items-center gap-2"><Check className={`size-4 ${p.highlight ? "text-accent-400" : "text-emerald-600"}`} />{f}</li>
                  ))}
                </ul>
                <Link to={primary.to} className={`mt-8 block rounded-full py-2.5 text-center font-medium ${p.highlight ? "bg-white text-brand-700 hover:bg-brand-50" : "bg-brand-700 text-white hover:bg-brand-800"}`}>
                  {p.cta}
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="faq" className="scroll-mt-16 bg-slate-50 py-20">
        <div className="mx-auto max-w-3xl px-4">
          <h2 className="text-center text-3xl font-bold tracking-tight text-slate-900">Questions, answered</h2>
          <div className="mt-10 space-y-3">
            {FAQ.map((f) => (
              <details key={f.q} className="group rounded-xl border border-slate-200 bg-white p-5">
                <summary className="flex cursor-pointer list-none items-center justify-between font-medium text-slate-900">
                  {f.q}<span className="text-slate-400 transition-transform group-open:rotate-45">+</span>
                </summary>
                <p className="mt-3 text-sm text-slate-600">{f.a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      <section className="py-20">
        <div className="mx-auto max-w-4xl px-4">
          <div className="rounded-3xl bg-gradient-to-br from-brand-700 to-brand-900 px-8 py-14 text-center text-white">
            <h2 className="text-3xl font-bold">Ready to ditch the paper bill book?</h2>
            <p className="mt-3 text-brand-100">Create your first GST invoice in under a minute.</p>
            <Link to={primary.to} className="mt-8 inline-flex items-center gap-2 rounded-full bg-accent-500 px-6 py-3 font-semibold text-slate-900 hover:bg-accent-400">
              {primary.label} <ArrowRight className="size-4" />
            </Link>
          </div>
        </div>
      </section>

      <footer className="border-t border-slate-200 py-10">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 text-sm text-slate-500 sm:flex-row">
          <Logo />
          <p>© {new Date().getFullYear()} Bahi. Made for Indian businesses.</p>
        </div>
      </footer>
    </div>
  );
}
