import { AlertTriangle } from "lucide-react";
import { Component, type ReactNode } from "react";
import { Button } from "./ui";

/**
 * Catches a crash while drawing a page, so one bad record shows a message instead of a blank screen.
 * After a new deploy, a tab that was already open may ask for page code that no longer exists; a reload fixes it.
 */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("Page crashed:", error);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = /dynamically imported module|Importing a module script failed|Loading chunk/i.test(error.message);
    return (
      <div className="mx-auto max-w-md py-20 text-center">
        <AlertTriangle className="mx-auto size-10 text-amber-400" />
        <h1 className="mt-4 text-lg font-semibold text-slate-900">{stale ? "Bahi was updated" : "This page couldn't be shown"}</h1>
        <p className="mt-1 text-sm text-slate-500">
          {stale ? "Reload to get the latest version." : "Something in the data made this page fail. Reloading may help; if not, please report it."}
        </p>
        {!stale && <p className="mt-3 break-words rounded bg-slate-100 px-3 py-2 font-mono text-xs text-slate-500">{error.message}</p>}
        <Button className="mt-5" onClick={() => window.location.reload()}>Reload</Button>
      </div>
    );
  }
}
