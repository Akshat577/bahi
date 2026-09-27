import { Download } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button, Card, ErrorNote, Spinner } from "../ui";

export function sourceLink(source: string | null, id: number | null): string | null {
  if (!source || id == null) return null;
  return { invoice: `/app/invoices/${id}`, payment: "/app/payments", expense: "/app/expenses", journal: "/app/accounts?tab=journal" }[source] ?? null;
}

export function SourceRef({ source, id, text }: { source: string | null; id: number | null; text: string | null }) {
  const to = sourceLink(source, id);
  if (!text) return <span className="text-slate-400">—</span>;
  return to ? <Link to={to} className="text-brand-700 hover:underline">{text}</Link> : <span>{text}</span>;
}

export function ReportCard({ title, subtitle, onExport, children, className }: {
  title: string; subtitle?: ReactNode; onExport?: () => void; children: ReactNode; className?: string;
}) {
  return (
    <Card className={className}>
      <div className="flex flex-wrap items-start justify-between gap-2 px-5 py-4">
        <div>
          <h2 className="font-semibold text-slate-900">{title}</h2>
          {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
        </div>
        {onExport && <Button size="sm" variant="secondary" onClick={onExport}><Download className="size-3.5" /> CSV</Button>}
      </div>
      {children}
    </Card>
  );
}

export function Loading<T>({ data, error, children }: { data: T | null; error: string | null; children: (d: T) => ReactNode }) {
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner />;
  return <>{children(data)}</>;
}

export function BalancedNote({ ok, what }: { ok: boolean; what: string }) {
  return ok
    ? <span className="text-xs text-emerald-600">✓ {what} balance.</span>
    : <span className="text-xs font-medium text-red-600">{what} do not balance. Check recent journal entries.</span>;
}
