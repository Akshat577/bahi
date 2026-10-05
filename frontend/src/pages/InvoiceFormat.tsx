import { ArrowLeft, CheckCircle2, ImagePlus, Printer, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import InvoiceDocument, { COPY_LABELS, DEFAULT_FORMAT, PAPER_WIDTH, pageCss } from "../components/invoice/InvoiceDocument";
import { Button, Card, cx, ErrorNote, Field, Input, PageHeader, Select } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { isoDate } from "../lib/format";
import { removeBackground, trimTransparent, type CleanMode } from "../lib/removeBackground";
import type { Business, Invoice, InvoiceFormat } from "../lib/types";

const TEMPLATES: { value: InvoiceFormat["template"]; label: string; text: string }[] = [
  { value: "classic", label: "Classic", text: "Clean, white, accent rules" },
  { value: "modern", label: "Modern", text: "Coloured header band" },
  { value: "compact", label: "Compact", text: "Boxed GST bill, fits more" },
  { value: "thermal", label: "Thermal", text: "80 mm till receipt" },
];
const SWATCHES = ["#1d4ed8", "#0f766e", "#7c3aed", "#be123c", "#c2410c", "#334155", "#000000"];
const TOGGLES: { key: keyof InvoiceFormat; label: string }[] = [
  { key: "show_hsn", label: "HSN/SAC column" },
  { key: "show_tax_summary", label: "Tax summary by GST rate" },
  { key: "show_amount_in_words", label: "Amount in words" },
  { key: "show_payment_status", label: "Received and balance due" },
  { key: "show_bank_details", label: "Bank details" },
  { key: "show_terms", label: "Terms & conditions" },
  { key: "show_signature", label: "Signature box" },
  { key: "show_upi_qr", label: "UPI QR code to pay" },
];

/** A realistic invoice to preview the format with, from the business's own details. */
function sample(business: Business): Invoice {
  const lines = [
    { name: "Steel almirah 4 door", hsn: "9403", qty: 2, unit: "pcs", rate: 8500, discount_pct: 5, tax_rate: 18 },
    { name: "Installation charges", hsn: "9987", qty: 1, unit: "job", rate: 750, discount_pct: 0, tax_rate: 18 },
    { name: "Plastic chair", hsn: "9401", qty: 6, unit: "pcs", rate: 420, discount_pct: 0, tax_rate: 12 },
  ].map((l, i) => {
    const taxable = Math.round(l.qty * l.rate * (1 - l.discount_pct / 100) * 100) / 100;
    const tax = Math.round(taxable * l.tax_rate) / 100;
    return { ...l, id: i + 1, item_id: null, taxable, tax_amount: tax, amount: Math.round((taxable + tax) * 100) / 100 };
  });
  const subtotal = lines.reduce((s, l) => s + l.taxable, 0);
  const tax = lines.reduce((s, l) => s + l.tax_amount, 0);
  const raw = subtotal + tax;
  const total = Math.round(raw);
  return {
    id: 0, type: "sale", number: `${business.sale_prefix}${business.next_sale_no}`, date: isoDate(), due_date: isoDate(new Date(Date.now() + 15 * 864e5)),
    party_id: null, party_name: "Sharma Traders", total, amount_paid: 5000, balance_due: total - 5000, status: "partial",
    converted_to_id: null, against_invoice_id: null, against_number: null, credited: 0,
    place_of_supply: business.state, is_interstate: false, subtotal, discount_total: 0, tax_total: tax,
    cgst: tax / 2, sgst: tax / 2, igst: 0, round_off: Math.round((total - raw) * 100) / 100, notes: "Delivery within 3 working days.",
    lines, payments: [], adjustments: [],
  };
}

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("That file isn't an image we can read"));
    img.src = URL.createObjectURL(file);
  });
}

function scaled(source: CanvasImageSource, w: number, h: number, maxW: number, maxH: number) {
  const scale = Math.min(1, maxW / w, maxH / h);
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(w * scale));
  canvas.height = Math.max(1, Math.round(h * scale));
  const ctx = canvas.getContext("2d")!;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas;
}

/** An upload as two PNGs: as uploaded, and with its background removed (null when nothing was removed).
 * Both are shrunk so they stay small enough to save with the settings and still print sharply. */
async function prepare(file: File, mode: CleanMode, maxW: number, maxH: number): Promise<{ original: string; cleaned: string | null }> {
  const img = await loadImage(file);
  URL.revokeObjectURL(img.src);
  // Work at a moderate size: enough detail for clean edges, fast even for a 12-megapixel phone photo.
  const work = scaled(img, img.naturalWidth, img.naturalHeight, 1200, 1200);
  const original = scaled(work, work.width, work.height, maxW, maxH).toDataURL("image/png");
  const ctx = work.getContext("2d")!;
  const pixels = ctx.getImageData(0, 0, work.width, work.height);
  if (!removeBackground(pixels, mode)) return { original, cleaned: null };
  ctx.putImageData(pixels, 0, 0);
  const tight = trimTransparent(work);
  return { original, cleaned: scaled(tight, tight.width, tight.height, maxW, maxH).toDataURL("image/png") };
}

// Light grey checks behind a preview show which parts are transparent.
const CHECKER = { backgroundImage: "repeating-conic-gradient(#e2e8f0 0 25%, #fff 0 50%)", backgroundSize: "12px 12px" };

function ImageField({ label, hint, mode, value, onChange, maxW, maxH }: {
  label: string; hint: string; mode: CleanMode; value: string | null; onChange: (v: string | null) => void; maxW: number; maxH: number;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The last upload, both ways, so the checkbox can switch between them without uploading again.
  const [upload, setUpload] = useState<{ original: string; cleaned: string | null } | null>(null);
  const [clean, setClean] = useState(true);
  const pick = (u: { original: string; cleaned: string | null }, useClean: boolean) => onChange(useClean && u.cleaned ? u.cleaned : u.original);

  return (
    <Field label={label} hint={hint}>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex h-16 w-32 items-center justify-center rounded-lg border border-dashed border-slate-300" style={value ? CHECKER : undefined}>
          {value ? <img src={value} alt="" className="max-h-14 max-w-28 object-contain" /> : <ImagePlus className="size-5 text-slate-300" />}
        </div>
        <label className={cx("cursor-pointer rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50", busy && "pointer-events-none opacity-60")}>
          {busy ? "Working…" : value ? "Replace" : "Upload"}
          <input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setError(null);
            setBusy(true);
            try {
              const u = await prepare(f, mode, maxW, maxH);
              setUpload(u);
              pick(u, clean);
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }} />
        </label>
        {value && <button type="button" className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => { setUpload(null); onChange(null); }} aria-label={`Remove ${label}`}><Trash2 className="size-4" /></button>}
      </div>
      <label className="mt-2 flex items-center gap-2 text-xs text-slate-600">
        <input type="checkbox" className="size-3.5 accent-brand-700" checked={clean} onChange={(e) => { setClean(e.target.checked); if (upload) pick(upload, e.target.checked); }} />
        Remove background (transparent PNG)
      </label>
      {upload && clean && !upload.cleaned && <p className="mt-1 text-xs text-amber-700">No plain background found to remove, so the image is used as uploaded.</p>}
      {!upload && value && <p className="mt-1 text-xs text-slate-400">Applies to the next upload.</p>}
      <ErrorNote message={error} />
    </Field>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <Card className="space-y-4 p-5"><h2 className="font-semibold text-slate-900">{title}</h2>{children}</Card>;
}

export default function InvoiceFormatPage() {
  const { business, refresh, can } = useAuth();
  const editable = can("settings", "write");
  const [fmt, setFmt] = useState<InvoiceFormat | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (business && !fmt) setFmt({ ...DEFAULT_FORMAT, ...business.invoice_format }); }, [business, fmt]);
  if (!business || !fmt) return null;

  const set = <K extends keyof InvoiceFormat>(k: K, v: InvoiceFormat[K]) => {
    setSaved(false);
    setFmt((f) => {
      const next = { ...f!, [k]: v };
      // Thermal printers take 80 mm rolls, and the thermal layout is built for them.
      if (k === "template") next.paper = v === "thermal" ? "thermal80" : next.paper === "thermal80" ? "a4" : next.paper;
      return next;
    });
  };
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api<Business>("/business/invoice-format", { method: "PUT", body: fmt });
      await refresh();
      setSaved(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };
  const inv = sample(business);

  return (
    <>
      <div className="no-print">
        <Link to="/app/settings" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Settings</Link>
        <PageHeader title="Invoice format" subtitle="How your invoices, estimates and notes look when printed or saved as PDF."
          actions={<>
            <Button variant="secondary" onClick={() => window.print()}><Printer className="size-4" /> Test print</Button>
            {editable && <Button onClick={save} loading={saving}>Save format</Button>}
          </>} />
        {!editable && <p className="mb-4 rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">Only the owner can change the invoice format.</p>}
        <ErrorNote message={error} />
        {saved && <p className="mb-3 flex items-center gap-1 text-sm text-emerald-600"><CheckCircle2 className="size-4" /> Saved. Every invoice prints this way now.</p>}
      </div>

      <div className="grid gap-6 xl:grid-cols-[400px_1fr]">
        <fieldset disabled={!editable} className="no-print space-y-5">
          <Section title="Layout">
            <div className="grid grid-cols-2 gap-2">
              {TEMPLATES.map((t) => (
                <button key={t.value} type="button" onClick={() => set("template", t.value)}
                  className={cx("rounded-lg border p-3 text-left", fmt.template === t.value ? "border-brand-500 bg-brand-50 ring-1 ring-brand-500" : "border-slate-200 hover:border-slate-300")}>
                  <span className="block text-sm font-medium text-slate-900">{t.label}</span>
                  <span className="text-xs text-slate-500">{t.text}</span>
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Paper">
                <Select value={fmt.paper} onChange={(e) => set("paper", e.target.value as InvoiceFormat["paper"])}>
                  <option value="a4">A4</option><option value="a5">A5 (half page)</option><option value="thermal80">Thermal 80 mm</option>
                </Select>
              </Field>
              <Field label="Copies" hint="Labelled for GST">
                <Select value={fmt.copies} onChange={(e) => set("copies", Number(e.target.value) as InvoiceFormat["copies"])}>
                  <option value={1}>1</option><option value={2}>2 (+ Duplicate)</option><option value={3}>3 (+ Triplicate)</option>
                </Select>
              </Field>
            </div>
            <Field label="Accent colour">
              <div className="flex flex-wrap items-center gap-2">
                {SWATCHES.map((c) => (
                  <button key={c} type="button" onClick={() => set("accent", c)} aria-label={`Colour ${c}`}
                    className={cx("size-7 rounded-full ring-offset-2", fmt.accent.toLowerCase() === c && "ring-2 ring-slate-900")} style={{ background: c }} />
                ))}
                <input type="color" value={fmt.accent} onChange={(e) => set("accent", e.target.value)} className="h-7 w-10 cursor-pointer rounded border border-slate-300" aria-label="Custom colour" />
              </div>
            </Field>
          </Section>

          <Section title="Branding">
            <ImageField label="Logo" mode="logo" hint="PNG or JPEG; background removed, shrunk to fit" value={fmt.logo} onChange={(v) => set("logo", v)} maxW={600} maxH={240} />
            <ImageField label="Signature or stamp" mode="stamp" hint="A photo or scan is fine: the paper is removed" value={fmt.signature} onChange={(v) => set("signature", v)} maxW={500} maxH={200} />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Invoice title" hint="“Bill of Supply” if not GST-registered"><Input value={fmt.title} maxLength={40} onChange={(e) => set("title", e.target.value)} /></Field>
              <Field label="Estimate title"><Input value={fmt.estimate_title} maxLength={40} onChange={(e) => set("estimate_title", e.target.value)} /></Field>
            </div>
            <Field label="Footer line" hint="e.g. Thank you for your business!"><Input value={fmt.footer ?? ""} maxLength={200} onChange={(e) => set("footer", e.target.value || null)} /></Field>
          </Section>

          <Section title="What to show">
            <div className="grid gap-2 sm:grid-cols-2">
              {TOGGLES.map((t) => (
                <label key={t.key} className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" className="size-4 accent-brand-700" checked={fmt[t.key] as boolean} onChange={(e) => set(t.key, e.target.checked as never)} />
                  {t.label}
                </label>
              ))}
            </div>
            <Field label="UPI ID for the QR code" hint="The QR asks for the balance due on unpaid sale invoices">
              <Input value={fmt.upi_id ?? ""} placeholder="yourshop@okhdfcbank" onChange={(e) => set("upi_id", e.target.value.trim() || null)} />
            </Field>
            <p className="text-xs text-slate-500">Bank details and terms come from <Link to="/app/settings" className="text-brand-700 hover:underline">Settings</Link>.</p>
            {editable && <Button type="button" variant="secondary" size="sm" onClick={() => { setSaved(false); setFmt({ ...DEFAULT_FORMAT }); }}><RotateCcw className="size-3.5" /> Reset to default</Button>}
          </Section>
        </fieldset>

        <div className={cx("mx-auto w-full", PAPER_WIDTH[fmt.paper])}>
          <style>{pageCss(fmt.paper)}</style>
          <p className="no-print mb-2 text-xs font-medium uppercase tracking-wide text-slate-400">Preview (sample invoice)</p>
          <div className="overflow-hidden rounded-xl shadow-sm ring-1 ring-slate-200 print:rounded-none print:shadow-none print:ring-0">
            <InvoiceDocument inv={inv} party={null} business={business} format={fmt} copyLabel={fmt.copies > 1 ? COPY_LABELS[0] : undefined} />
          </div>
        </div>
      </div>
    </>
  );
}
