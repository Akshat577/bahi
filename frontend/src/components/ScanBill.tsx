import { Camera } from "lucide-react";
import { useRef, useState } from "react";
import { uploadFile } from "../lib/api";
import type { BillDraft } from "../lib/types";
import { Button } from "./ui";

export interface Scanned { draft: BillDraft; preview: string; isPdf: boolean }

/** Phone photos are often 5–10 MB; 2000 px is plenty to read a bill and uploads in a moment. */
async function shrinkPhoto(file: File): Promise<File> {
  if (!file.type.startsWith("image/") || file.type === "image/heic" || file.type === "image/heif") return file;
  const img = new Image();
  img.src = URL.createObjectURL(file);
  try {
    await img.decode();
  } catch {
    return file; // let the server say what's wrong with it
  } finally {
    URL.revokeObjectURL(img.src);
  }
  const scale = Math.min(1, 2000 / Math.max(img.naturalWidth, img.naturalHeight));
  if (scale === 1 && file.size < 2_000_000) return file;
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(img.naturalWidth * scale);
  canvas.height = Math.round(img.naturalHeight * scale);
  canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.88));
  return blob ? new File([blob], "bill.jpg", { type: "image/jpeg" }) : file;
}

/** "Scan bill": pick or take a photo (or PDF) of a supplier's bill; AI reads it into a draft purchase. */
export default function ScanBill({ onScanned, onError, variant = "secondary" }: {
  onScanned: (s: Scanned) => void; onError: (message: string | null) => void; variant?: "primary" | "secondary";
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <Button variant={variant} loading={busy} onClick={() => input.current?.click()} title="Photo or PDF of a supplier's bill">
        <Camera className="size-4" /> {busy ? "Reading bill…" : "Scan bill"}
      </Button>
      {busy && <span className="text-xs text-slate-500">Usually 10–30 seconds; up to a minute when the AI service is busy.</span>}
      <input
        ref={input}
        type="file"
        accept="image/*,application/pdf"
        hidden
        onChange={async (e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          setBusy(true);
          onError(null);
          try {
            const small = await shrinkPhoto(file);
            const draft = await uploadFile<BillDraft>("/invoices/scan-bill", small);
            onScanned({ draft, preview: URL.createObjectURL(file), isPdf: file.type === "application/pdf" });
          } catch (err) {
            onError((err as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      />
    </>
  );
}
