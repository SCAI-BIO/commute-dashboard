import { BarChart3, Info } from "lucide-react";
import type { ReactNode } from "react";

import type { PredictionRoute } from "../api";
import { PREVIEW_MODE_TEXT } from "../constants";
import { TopBar } from "./TopBar";

interface AppShellProps {
  routes: PredictionRoute[];
  activeRouteId?: string | null;
  onNavigate: (routeId: string) => void;
  onLogout?: () => void;
  children: ReactNode;
}

/** Full result-view chrome: sidebar + top bar + scrolling content + footer. */
export function AppShell({
  routes,
  activeRouteId,
  onNavigate,
  onLogout,
  children
}: AppShellProps) {
  return (
    <div className="flex flex-col h-screen overflow-hidden bg-[#faf7f5] dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <TopBar onLogout={onLogout} />
      <div className="flex flex-1 overflow-hidden">
        <Sidebar routes={routes} activeRouteId={activeRouteId} onNavigate={onNavigate} />
        <div className="flex-1 flex flex-col overflow-hidden">
          <main className="flex-1 overflow-y-auto px-8 py-6">{children}</main>
          <Footer />
        </div>
      </div>
    </div>
  );
}

function Sidebar({
  routes,
  activeRouteId,
  onNavigate
}: {
  routes: PredictionRoute[];
  activeRouteId?: string | null;
  onNavigate: (routeId: string) => void;
}) {
  return (
    <aside className="w-60 flex-none flex flex-col bg-white dark:bg-slate-800 border-r border-slate-200/70 dark:border-slate-700/70 px-4 py-5">
      <nav aria-label="Prediction routes" className="flex flex-col gap-1">
        {routes.map((route) => {
          const active = activeRouteId === route.id;
          return (
            <button
              key={route.id}
              type="button"
              onClick={() => onNavigate(route.id)}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 w-full text-left px-3 py-2 rounded-lg text-sm transition-colors ${
                active
                  ? "bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 font-medium"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
              }`}
            >
              <BarChart3 size={16} />
              {route.label}
            </button>
          );
        })}
      </nav>

      <div className="mt-auto">
        <div className="rounded-xl border border-blue-100 dark:border-blue-900/50 bg-blue-50 dark:bg-blue-950/50 px-3 py-3">
          <div className="flex items-center gap-1.5 text-blue-700 dark:text-blue-300 mb-1.5">
            <Info size={13} />
            <span className="text-[11px] font-semibold uppercase tracking-wide">Assessment Context</span>
          </div>
          <p className="text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
            <span className="font-semibold text-slate-600 dark:text-slate-300">PREVIEW MODE</span>
            <br />
            {PREVIEW_MODE_TEXT}
          </p>
        </div>
      </div>
    </aside>
  );
}

function Footer() {
  return (
    <footer className="flex-none flex items-center justify-end gap-6 px-8 py-3 text-xs text-slate-400 dark:text-slate-500 border-t border-slate-200/60 dark:border-slate-700/60">
      <a href="#" className="hover:text-slate-600 dark:hover:text-slate-300 transition-colors">Privacy Policy</a>
      <a href="#" className="hover:text-slate-600 dark:hover:text-slate-300 transition-colors">Terms of Service</a>
    </footer>
  );
}
