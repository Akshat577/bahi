import { cx, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, inr, isoDate, num } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { Loading, ReportCard } from "./common";

interface Stock { items: { id: number; name: string; unit: string; stock_qty: number; purchase_price: number; sale_price: number; value: number; low: boolean }[]; total_value: number }

export default function StockView() {
  const { data, error } = useFetch(() => api<Stock>("/reports/stock"));
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <ReportCard title="Stock summary" subtitle={`Closing value ${inr(d.total_value)} at purchase price`}
          onExport={() => downloadCsv(`stock_${isoDate()}.csv`, [["Item", "Qty", "Unit", "Purchase price", "Sale price", "Value"], ...d.items.map((i) => [i.name, i.stock_qty, i.unit, i.purchase_price, i.sale_price, i.value])])}>
          <Table>
            <thead><tr><th>Item</th><th className="text-right!">Qty</th><th className="text-right!">Purchase price</th><th className="text-right!">Sale price</th><th className="text-right!">Stock value</th></tr></thead>
            <tbody>
              {d.items.map((i) => (
                <tr key={i.id}>
                  <td className="font-medium text-slate-900">{i.name}</td>
                  <td className={cx("text-right tabular-nums", i.low && "font-medium text-red-600")}>{num(i.stock_qty)} {i.unit}</td>
                  <td className="text-right tabular-nums">{inr(i.purchase_price)}</td>
                  <td className="text-right tabular-nums">{inr(i.sale_price)}</td>
                  <td className="text-right tabular-nums">{inr(i.value)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </ReportCard>
      )}
    </Loading>
  );
}
