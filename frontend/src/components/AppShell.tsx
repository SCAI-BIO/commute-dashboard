import { BarChart3, Info, UsersRound } from "lucide-react";
import type { ReactNode } from "react";

import type { PredictionRoute } from "../api";
import { PREVIEW_MODE_TEXT } from "../constants";
import { TopBar } from "./TopBar";

export type RouteDiscoveryStatus = "idle" | "loading" | "ready" | "error";

interface AppShellProps {
  routes: PredictionRoute[];
  routeDiscoveryStatus: RouteDiscoveryStatus;
  routeDiscoveryError?: string | null;
  onRetryRoutes?: () => void;
  activeRouteId?: string | null;
  activeSection?: "patients" | "route";
  selectedPatientName?: string | null;
  selectedPatientId?: string | null;
  onNavigatePatients: () => void;
  onNavigatePatient?: () => void;
  onNavigateRoute: (routeId: string) => void;
  onLogout?: () => void;
  children: ReactNode;
}

/** Full app chrome: patient-aware sidebar + top bar + scrolling content. */
export function AppShell({
  routes,
  routeDiscoveryStatus,
  routeDiscoveryError,
  onRetryRoutes,
  activeRouteId,
  activeSection = "route",
  selectedPatientName,
  selectedPatientId,
  onNavigatePatients,
  onNavigatePatient,
  onNavigateRoute,
  onLogout,
  children
}: AppShellProps) {
  return (
    <div className="flex flex-col h-screen overflow-hidden bg-[#faf7f5] dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <TopBar onLogout={onLogout} />
      <div className="flex flex-1 overflow-hidden">
        <Sidebar
          routes={routes}
          routeDiscoveryStatus={routeDiscoveryStatus}
          routeDiscoveryError={routeDiscoveryError}
          onRetryRoutes={onRetryRoutes}
          activeRouteId={activeRouteId}
          activeSection={activeSection}
          selectedPatientName={selectedPatientName}
          selectedPatientId={selectedPatientId}
          onNavigatePatients={onNavigatePatients}
          onNavigatePatient={onNavigatePatient}
          onNavigateRoute={onNavigateRoute}
        />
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
  routeDiscoveryStatus,
  routeDiscoveryError,
  onRetryRoutes,
  activeRouteId,
  activeSection,
  selectedPatientName,
  selectedPatientId,
  onNavigatePatients,
  onNavigatePatient,
  onNavigateRoute
}: Omit<AppShellProps, "children" | "onLogout">) {
  return (
    <aside className="w-60 flex-none flex flex-col bg-white dark:bg-slate-800 border-r border-slate-200/70 dark:border-slate-700/70 px-4 py-5">
      <nav aria-label="Patients" className="flex flex-col gap-1">
        <button
          type="button"
          onClick={onNavigatePatients}
          aria-current={activeSection === "patients" ? "page" : undefined}
          className={`flex items-center gap-2.5 w-full text-left px-3 py-2 rounded-lg text-sm transition-colors ${
            activeSection === "patients"
              ? "bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 font-medium"
              : "text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
          }`}
        >
          <UsersRound size={16} />
          Patients
        </button>
      </nav>

      <div className="mt-4 rounded-xl border border-slate-200/70 dark:border-slate-700/70 bg-slate-50/70 dark:bg-slate-900/40 px-3 py-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Selected patient
        </p>
        {selectedPatientId && selectedPatientName ? (
          <>
            <p className="mt-1 text-sm font-medium text-slate-800 dark:text-slate-100">
              {selectedPatientName}
            </p>
            {onNavigatePatient && (
              <button
                type="button"
                onClick={onNavigatePatient}
                className="mt-1 text-[11px] font-semibold text-blue-700 dark:text-blue-300 hover:underline"
              >
                View profile
              </button>
            )}
          </>
        ) : (
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            None. Choose a patient to open a route.
          </p>
        )}
      </div>

      <p className="mt-5 mb-1 px-3 text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500">
        Prediction routes
      </p>
      <nav aria-label="Prediction routes" className="flex flex-col gap-1">
        {routeDiscoveryStatus === "loading" || routeDiscoveryStatus === "idle" ? (
          <p className="px-3 text-xs text-slate-400 dark:text-slate-500">Loading routes…</p>
        ) : routeDiscoveryStatus === "error" ? (
          <div className="px-3 text-xs text-red-600 dark:text-red-400">
            <p>{routeDiscoveryError ?? "Unable to load prediction routes."}</p>
            {onRetryRoutes && (
              <button
                type="button"
                onClick={onRetryRoutes}
                className="mt-1 font-semibold underline underline-offset-2"
              >
                Retry
              </button>
            )}
          </div>
        ) : routes.length === 0 ? (
          <p className="px-3 text-xs text-slate-400 dark:text-slate-500">
            No prediction routes are enabled.
          </p>
        ) : (
          routes.map((route) => {
            const active = activeSection === "route" && activeRouteId === route.id;
            return (
              <button
                key={route.id}
                type="button"
                onClick={() => onNavigateRoute(route.id)}
                aria-current={active ? "page" : undefined}
                title={
                  selectedPatientId
                    ? undefined
                    : "Select a patient before opening a route"
                }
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
          })
        )}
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
