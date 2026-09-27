import { fmtDate, inr } from "./format";
import type { Business } from "./types";

export interface DueInvoice { number: string; date: string; balance_due: number; days_overdue: number }

/** WhatsApp payment reminder. Lists overdue invoices first, and bank details if the business has them. */
export function reminderText(business: Business | null, partyName: string, balance: number, invoices: DueInvoice[]) {
  const overdue = invoices.filter((i) => i.days_overdue > 0);
  const lines = [
    `Dear ${partyName},`,
    "",
    `This is a friendly reminder from ${business?.name ?? "us"}. Your outstanding balance is ${inr(balance)}.`,
  ];
  if (overdue.length) {
    lines.push("", "Overdue invoices:");
    for (const i of overdue) lines.push(`• ${i.number} dated ${fmtDate(i.date)}: ${inr(i.balance_due)} (${i.days_overdue} days overdue)`);
  }
  if (business?.bank_details) lines.push("", `Bank details: ${business.bank_details}`);
  lines.push("", "Kindly arrange the payment at the earliest. Please ignore if already paid.", "Thank you!");
  return lines.join("\n");
}

export function whatsappUrl(phone: string | null | undefined, text: string) {
  const digits = phone?.replace(/\D/g, "") ?? "";
  const to = digits.length === 10 ? `91${digits}` : digits;
  return `https://wa.me/${to}?text=${encodeURIComponent(text)}`;
}
