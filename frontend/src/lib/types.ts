export type InvoiceType = "sale" | "purchase" | "estimate";
export type PaymentMode = "cash" | "upi" | "bank" | "cheque" | "card";

export interface User {
  id: number;
  name: string;
  email: string;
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
  purchase_prefix: string;
  bank_details: string | null;
  terms: string | null;
  next_sale_no: number;
  next_estimate_no: number;
  next_purchase_no: number;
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
  status: "paid" | "partial" | "unpaid" | "overdue" | "open" | "converted";
  converted_to_id: number | null;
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
  reference: string | null;
  notes: string | null;
}

export interface Expense {
  id: number;
  category: string;
  date: string;
  amount: number;
  mode: PaymentMode;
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
  entity_type: "party" | "item" | "sale" | "purchase" | "estimate" | "payment" | "expense" | "business";
  entity_id: number;
  label: string;
  /** field → [before, after] */
  changes: Record<string, [unknown, unknown]>;
  exists: boolean;
}
