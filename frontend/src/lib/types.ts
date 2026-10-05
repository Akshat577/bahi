export type InvoiceType = "sale" | "purchase" | "estimate" | "credit_note" | "debit_note";
export type PaymentMode = "cash" | "upi" | "bank" | "cheque" | "card";

export interface User {
  id: number;
  name: string;
  email: string;
  email_verified: boolean;
}

export interface Business {
  id: number;
  name: string;
  gstin: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  state: string | null;
  sale_prefix: string;
  estimate_prefix: string;
  credit_note_prefix: string;
  debit_note_prefix: string;
  purchase_prefix: string;
  bank_details: string | null;
  terms: string | null;
  next_sale_no: number;
  next_estimate_no: number;
  next_credit_note_no: number;
  next_debit_note_no: number;
  lock_date: string | null;
  next_purchase_no: number;
  invoice_format: InvoiceFormat;
}

/** How invoices print. Saved per business; see InvoiceFormat in backend/app/routers/business/schemas.py. */
export interface InvoiceFormat {
  template: "classic" | "modern" | "compact" | "thermal";
  paper: "a4" | "a5" | "thermal80";
  accent: string;
  title: string;
  estimate_title: string;
  logo: string | null;
  signature: string | null;
  upi_id: string | null;
  footer: string | null;
  copies: 1 | 2 | 3;
  show_hsn: boolean;
  show_tax_summary: boolean;
  show_amount_in_words: boolean;
  show_bank_details: boolean;
  show_terms: boolean;
  show_signature: boolean;
  show_payment_status: boolean;
  show_upi_qr: boolean;
}

export interface Party {
  id: number;
  name: string;
  party_type: "customer" | "supplier";
  phone: string | null;
  email: string | null;
  gstin: string | null;
  address: string | null;
  state: string | null;
  opening_balance: number;
  balance: number;
  last_reminded_at: string | null;
  created_at: string;
}

export interface Item {
  id: number;
  name: string;
  code: string | null;
  hsn: string | null;
  unit: string;
  sale_price: number;
  purchase_price: number;
  tax_rate: number;
  stock_qty: number;
  low_stock_alert: number;
  track_stock: boolean;
}

export interface Line {
  id?: number;
  item_id: number | null;
  name: string;
  hsn: string | null;
  qty: number;
  unit: string | null;
  rate: number;
  discount_pct: number;
  tax_rate: number;
  taxable?: number;
  tax_amount?: number;
  amount?: number;
}

export interface InvoiceSummary {
  id: number;
  type: InvoiceType;
  number: string;
  date: string;
  due_date: string | null;
  party_id: number | null;
  party_name: string;
  total: number;
  amount_paid: number;
  balance_due: number;
  status: "paid" | "partial" | "unpaid" | "overdue" | "open" | "converted" | "issued";
  converted_to_id: number | null;
  against_invoice_id: number | null;
  against_number: string | null;
  /** Credit/debit notes raised against this sale or purchase. */
  credited: number;
}

export interface Invoice extends InvoiceSummary {
  place_of_supply: string | null;
  is_interstate: boolean;
  subtotal: number;
  discount_total: number;
  tax_total: number;
  cgst: number;
  sgst: number;
  igst: number;
  round_off: number;
  notes: string | null;
  lines: Line[];
  payments: Payment[];
  adjustments: { id: number; type: InvoiceType; number: string; date: string; total: number }[];
}

export interface Payment {
  id: number;
  direction: "in" | "out";
  party_id: number | null;
  party_name: string;
  invoice_id: number | null;
  invoice_number: string | null;
  date: string;
  amount: number;
  mode: PaymentMode;
  account_id: number | null;
  account_name: string | null;
  reference: string | null;
  notes: string | null;
}

export interface Expense {
  id: number;
  category: string;
  date: string;
  amount: number;
  mode: PaymentMode;
  account_id: number | null;
  account_name: string | null;
  notes: string | null;
}

export interface LedgerEntry {
  date: string;
  kind: string;
  ref: string | null;
  invoice_id: number | null;
  debit: number;
  credit: number;
  balance: number;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  user_name: string;
  action: "create" | "update" | "delete";
  entity_type: "party" | "item" | "sale" | "purchase" | "estimate" | "credit_note" | "debit_note" | "payment" | "expense" | "business" | "account" | "journal" | "member";
  entity_id: number;
  label: string;
  /** field → [before, after] */
  changes: Record<string, [unknown, unknown]>;
  exists: boolean;
}

export type AccountType = "asset" | "liability" | "equity" | "income" | "expense";

export interface Account {
  id: number;
  name: string;
  type: AccountType;
  subtype: "cash" | "bank" | "receivable" | "payable" | "tax" | null;
  system_key: string | null;
  is_system: boolean;
  /** Debit-positive. */
  opening_balance: number;
  details: string | null;
  /** Debit-positive, as of today. */
  balance: number;
}

export interface JournalEntry {
  id: number;
  number: string;
  date: string;
  narration: string | null;
  total: number;
  lines: { id: number; account_id: number; account_name: string; party_id: number | null; party_name: string | null; debit: number; credit: number }[];
}

export type Area = "masters" | "sales" | "purchases" | "payments" | "expenses" | "accounting" | "banking" | "gst" | "reports" | "audit" | "settings" | "team";
export type Level = "read" | "write" | "full";

export interface Me {
  user: User;
  business: Business;
  role: "owner" | "accountant" | "staff" | "ca";
  role_label: string;
  permissions: Partial<Record<Area, Level>>;
  can_lock: boolean;
  businesses: { id: number; name: string; role: string }[];
}

/** A purchase read from a photo or PDF of a supplier's bill. Not saved: it fills the purchase form. */
export interface BillDraft {
  supplier: { name: string | null; gstin: string | null; state: string | null; address: string | null; phone: string | null; email: string | null };
  party_id: number | null;
  number: string | null;
  date: string;
  due_date: string | null;
  place_of_supply: string | null;
  lines: { item_id: number | null; name: string; hsn: string | null; qty: number; unit: string | null; rate: number; discount_pct: number; tax_rate: number }[];
  bill_total: number | null;
  computed_total: number;
  warnings: string[];
  duplicate: { id: number; number: string } | null;
}
