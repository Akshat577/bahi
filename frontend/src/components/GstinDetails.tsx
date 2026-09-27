import { AlertTriangle, BadgeCheck, Loader2, RotateCcw } from "lucide-react";
import { Link } from "react-router-dom";
import { fmtDate } from "../lib/format";
import type { useGstinLookup } from "../lib/gstin";
import { cx } from "./ui";

/** What we know about a typed GSTIN: live registration details, or what the number itself tells us. */
export default function GstinDetails({ lookup, currentPartyId }: { lookup: ReturnType<typeof useGstinLookup>; currentPartyId?: number }) {
  if (lookup.status === "idle" || lookup.status === "incomplete") return null;
  if (lookup.status === "invalid")
    return <p className="mt-1.5 text-xs text-red-600">This GSTIN's check digit doesn't match. There's probably a typo.</p>;
  if (lookup.status === "loading")
    return <p className="mt-1.5 flex items-center gap-1.5 text-xs text-slate-500"><Loader2 className="size-3.5 animate-spin" /> Looking up GST records…</p>;
  if (lookup.status === "error") return <p className="mt-1.5 text-xs text-amber-700">{lookup.message}</p>;
  if (lookup.status !== "done") return null;

  const i = lookup.info;
  const cancelled = i.status && i.status.toLowerCase() !== "active";
  const duplicate = i.existing_party && i.existing_party.id !== currentPartyId ? i.existing_party : null;
  return (
    <div className={cx("mt-2 rounded-lg border p-3 text-xs", cancelled ? "border-red-200 bg-red-50" : "border-slate-200 bg-slate-50")}>
      {i.source === "gst" ? (
        <>
          <div className="flex items-start justify-between gap-2">
            <p className="flex items-center gap-1.5 font-medium text-slate-900">
              {cancelled ? <AlertTriangle className="size-3.5 text-red-600" /> : <BadgeCheck className="size-3.5 text-emerald-600" />}
              {i.legal_name}
            </p>
            <span className={cx("rounded px-1.5 py-0.5 font-medium", cancelled ? "bg-red-100 text-red-700" : "bg-emerald-100 text-emerald-700")}>{i.status}</span>
          </div>
          {i.trade_name && i.trade_name !== i.legal_name && <p className="mt-0.5 text-slate-600">Trade name: {i.trade_name}</p>}
          <p className="mt-0.5 text-slate-500">
            {[i.constitution ?? i.entity_type, i.taxpayer_type, i.registration_date && `registered ${fmtDate(i.registration_date)}`].filter(Boolean).join(" · ")}
          </p>
          {cancelled && <p className="mt-1 font-medium text-red-700">This GSTIN is {i.status?.toLowerCase()}{i.cancellation_date ? ` since ${fmtDate(i.cancellation_date)}` : ""}. Input tax credit on bills from it can be denied.</p>}
          <p className="mt-1.5 flex items-center gap-2 text-slate-400">
            From GST records{i.cached && i.fetched_at ? `, checked ${fmtDate(i.fetched_at.slice(0, 10))}` : ""}
            <button type="button" onClick={lookup.refresh} className="inline-flex items-center gap-0.5 text-brand-700 hover:underline"><RotateCcw className="size-3" /> Refresh</button>
          </p>
        </>
      ) : (
        <p className="text-slate-600">
          {i.source === "gstr2b" && <>Name from your GSTR-2B: <span className="font-medium text-slate-900">{i.trade_name}</span>. </>}
          PAN {i.pan} · {i.entity_type ?? "entity"} · {i.state ?? "unknown state"}.
          <span className="block text-slate-400">Live GST lookup is off, so enter the name and address by hand.</span>
        </p>
      )}
      {duplicate && (
        <p className="mt-1.5 text-amber-700">
          Already saved as <Link to={`/app/parties/${duplicate.id}`} className="font-medium underline">{duplicate.name}</Link>.
        </p>
      )}
    </div>
  );
}
