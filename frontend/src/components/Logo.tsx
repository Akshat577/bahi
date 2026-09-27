import { Link } from "react-router-dom";

export default function Logo({ to = "/", light = false }: { to?: string; light?: boolean }) {
  return (
    <Link to={to} className="flex items-center gap-2">
      <img src="/logo.svg" alt="" className="size-8" />
      <span className={`text-lg font-bold tracking-tight ${light ? "text-white" : "text-slate-900"}`}>Bahi</span>
    </Link>
  );
}
