/**
 * Does every word of `query` start a word in `text`? "rent" matches "Rent" and "Rental" but not "Current",
 * so a search used to select-all-and-act only picks what was meant. Words split on anything that isn't a
 * letter or digit, so UPI narrations like "UPI-DELHIVERY-delhivery@ybl" match "delhivery" and "ybl".
 * Short numbers are amounts and must match exactly ("500" isn't 5,000); long ones (9+ digits) are
 * references and match by prefix.
 */
export function matchesSearch(query: string, ...fields: (string | number | null | undefined)[]) {
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return true;
  const words = fields.join(" ").toLowerCase().split(/[^a-z0-9.]+/).filter(Boolean);
  return terms.every((t) => {
    const amount = /^\d+(\.\d+)?$/.test(t) && t.replace(".", "").length < 9;
    return words.some((w) => (amount && /^\d+(\.\d+)?$/.test(w) ? Number(w) === Number(t) : w.startsWith(t)));
  });
}
