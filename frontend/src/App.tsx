import { useCallback, useEffect, useState, type ReactNode } from "react";

import type { PredictionRoute } from "./api";
import { AppShell } from "./components/AppShell";
import { PatientProvider, type PatientApi } from "./context/PatientContext";
import { ThemeProvider } from "./context/ThemeContext";
import { useAuth } from "./hooks/useAuth";
import { usePatients } from "./hooks/usePatients";
import {
  createRouteEntry,
  routeEntryKey,
  usePredictionRoutes
} from "./hooks/usePredictionRoutes";
import {
  getStoredSelectedPatientId,
  parseAppLocation,
  parseViewParam,
  patientPath,
  patientRoutePath,
  patientsPath,
  persistSelectedPatientId,
  withViewParam
} from "./lib/auth";
import { isLegacyRoleResultId } from "./lib/legacyRoutes";
import { patientDisplayName } from "./lib/patientFormat";
import { LoginView } from "./views/LoginView";
import { PatientListView } from "./views/PatientListView";
import { PatientProfileView } from "./views/PatientProfileView";
import { PredictionRouteView } from "./views/PredictionRouteView";
import "./App.css";

/**
 * Top-level orchestrator. Patient selection is shared context; route discovery
 * supplies the route list and output descriptors. No route ids, feature names,
 * or output layouts are hard-coded here.
 */
function App() {
  return (
    <ThemeProvider>
      <AppContent />
    </ThemeProvider>
  );
}

function AppContent() {
  const auth = useAuth();
  const authenticated = auth.authChecked && auth.isAuthenticated;
  const patientsApi = usePatients(authenticated);
  const discovery = usePredictionRoutes(authenticated);

  const [locationState, setLocationState] = useState(() => ({
    pathname: window.location.pathname,
    search: window.location.search
  }));
  const [selectedPatientId, setSelectedPatientId] = useState<string | null>(() =>
    getStoredSelectedPatientId()
  );

  useEffect(() => {
    const onPopState = () =>
      setLocationState({
        pathname: window.location.pathname,
        search: window.location.search
      });
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const selectPatient = useCallback((patientId: string | null) => {
    setSelectedPatientId(patientId);
    persistSelectedPatientId(patientId);
  }, []);

  const navigate = useCallback(
    (path: string, options: { replace?: boolean } = {}) => {
      const currentPath = `${window.location.pathname}${window.location.search}`;
      if (currentPath !== path) {
        if (options.replace) {
          window.history.replaceState({}, "", path);
        } else {
          window.history.pushState({}, "", path);
        }
      }
      const url = new URL(path, window.location.origin);
      setLocationState({ pathname: url.pathname, search: url.search });
    },
    []
  );

  useEffect(() => {
    if (auth.authChecked && !auth.isAuthenticated) {
      selectPatient(null);
    }
  }, [auth.authChecked, auth.isAuthenticated, selectPatient]);

  const patients = patientsApi.state.status === "ready" ? patientsApi.state.patients : [];
  const selectedPatient =
    patients.find((patient) => patient.id === selectedPatientId) ?? null;
  const location = parseAppLocation(locationState.pathname);
  // A patient id in the URL is authoritative for navigation even before the
  // selection effect runs (for example on a hard refresh of a route URL).
  const urlSelectedPatient =
    location.kind === "patient" || location.kind === "route"
      ? patients.find((patient) => patient.id === location.patientId) ?? null
      : null;
  const activePatient = urlSelectedPatient ?? selectedPatient;

  // A stored or URL-selected patient must still exist on the server.
  useEffect(() => {
    if (patientsApi.state.status !== "ready") return;
    if (selectedPatientId !== null && !patients.some((patient) => patient.id === selectedPatientId)) {
      selectPatient(null);
    }
  }, [patientsApi.state.status, patients, selectedPatientId, selectPatient]);

  // Opening a patient URL establishes the shared selection.
  useEffect(() => {
    if (patientsApi.state.status !== "ready") return;
    if (location.kind !== "patient" && location.kind !== "route") return;
    const exists = patients.some((patient) => patient.id === location.patientId);
    if (exists && selectedPatientId !== location.patientId) {
      selectPatient(location.patientId);
    }
  }, [patientsApi.state.status, patients, location, selectedPatientId, selectPatient]);

  // Root and legacy result paths redirect into the patient-centric flow.
  useEffect(() => {
    if (!authenticated) return;

    if (location.kind === "root") {
      if (patientsApi.state.status === "loading" || patientsApi.state.status === "idle") return;
      const validSelection =
        selectedPatient !== null ? patientPath(selectedPatient.id) : null;
      navigate(validSelection ?? patientsPath(), { replace: true });
      return;
    }

    if (location.kind !== "legacy-result") return;
    if (patientsApi.state.status === "loading" || patientsApi.state.status === "idle") return;

    if (!selectedPatient) {
      navigate(patientsPath(), { replace: true });
      return;
    }

    if (isLegacyRoleResultId(location.routeId)) {
      const discoveryState = discovery.discovery;
      if (discoveryState.status === "loading" || discoveryState.status === "idle") {
        return;
      }
      if (discoveryState.status === "error") {
        // Discovery failed; the patient list remains usable and shows the
        // route error in the sidebar rather than stranding this legacy URL.
        navigate(patientsPath(), { replace: true });
        return;
      }
      if (discoveryState.status !== "ready") return;
      const target = discoveryState.defaultRouteId;
      navigate(
        target ? patientRoutePath(selectedPatient.id, target) : patientsPath(),
        { replace: true }
      );
      return;
    }

    navigate(patientRoutePath(selectedPatient.id, location.routeId), { replace: true });
  }, [
    authenticated,
    patientsApi.state.status,
    selectedPatient,
    selectedPatientId,
    location,
    discovery.discovery,
    navigate
  ]);

  if (!auth.authChecked) {
    return <FullScreenMessage>Checking authentication…</FullScreenMessage>;
  }

  if (auth.authRequired && !auth.isAuthenticated) {
    return (
      <LoginView
        isLoginSubmitting={auth.isLoginSubmitting}
        loginError={auth.loginError}
        onLogin={auth.attemptLogin}
      />
    );
  }

  const patientApiValue: PatientApi = {
    ...patientsApi,
    selectedPatientId,
    selectedPatient,
    selectPatient
  };

  const routes =
    discovery.discovery.status === "ready" ? discovery.discovery.routes : [];

  const activeSection = location.kind === "route" ? "route" : "patients";
  const activeRouteId = location.kind === "route" ? location.routeId : null;

  const shell = (children: ReactNode) => (
    <PatientProvider value={patientApiValue}>
      <AppShell
        routes={routes}
        routeDiscoveryStatus={discovery.discovery.status}
        routeDiscoveryError={
          discovery.discovery.status === "error" ? discovery.discovery.message : null
        }
        onRetryRoutes={discovery.retry}
        activeRouteId={activeRouteId}
        activeSection={activeSection}
        selectedPatientName={activePatient ? patientDisplayName(activePatient) : null}
        selectedPatientId={activePatient?.id ?? null}
        onNavigatePatients={() => navigate(patientsPath())}
        onNavigatePatient={
          activePatient ? () => navigate(patientPath(activePatient.id)) : undefined
        }
        onNavigateRoute={(routeId) => {
          if (activePatient) {
            navigate(patientRoutePath(activePatient.id, routeId));
          } else {
            navigate(patientsPath());
          }
        }}
        onLogout={auth.authRequired ? auth.signOut : undefined}
      >
        {children}
      </AppShell>
    </PatientProvider>
  );

  if (location.kind === "root" || location.kind === "legacy-result") {
    return shell(
      <p className="text-sm text-slate-500 dark:text-slate-400 text-center py-10">
        {location.kind === "legacy-result" && !selectedPatient
          ? "Choose a patient to open this result view."
          : "Opening patients…"}
      </p>
    );
  }

  if (location.kind === "patients") {
    return shell(
      <PatientListView
        onOpenPatient={(patientId) => {
          selectPatient(patientId);
          navigate(patientPath(patientId));
        }}
      />
    );
  }

  if (location.kind === "patient") {
    return shell(
      <PatientProfileView
        patientId={location.patientId}
        routes={routes}
        onBack={() => navigate(patientsPath())}
        onOpenRoute={(routeId) => {
          if (activePatient) {
            navigate(patientRoutePath(activePatient.id, routeId));
          } else {
            navigate(patientsPath());
          }
        }}
      />
    );
  }

  if (location.kind === "route") {
    if (patientsApi.state.status === "loading" || patientsApi.state.status === "idle") {
      return shell(
        <p className="text-sm text-slate-500 dark:text-slate-400 text-center py-10">
          Loading patient…
        </p>
      );
    }

    const patient = patients.find((candidate) => candidate.id === location.patientId) ?? null;
    if (!patient) {
      return shell(
        <NotFoundPatient
          patientId={location.patientId}
          onBack={() => navigate(patientsPath())}
        />
      );
    }

    if (discovery.discovery.status === "loading" || discovery.discovery.status === "idle") {
      return shell(
        <p className="text-sm text-slate-500 dark:text-slate-400 text-center py-10">
          Loading prediction routes…
        </p>
      );
    }

    if (discovery.discovery.status === "error") {
      return shell(
        <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            <span className="block font-semibold text-slate-900 dark:text-slate-100">
              Prediction routes unavailable.
            </span>
            {discovery.discovery.message}
          </p>
          <button
            type="button"
            onClick={discovery.retry}
            className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
          >
            Retry
          </button>
        </div>
      );
    }

    if (routes.length === 0) {
      return shell(
        <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            <span className="block font-semibold text-slate-900 dark:text-slate-100">
              No prediction routes are enabled.
            </span>
            Ask an administrator to enable a prediction route.
          </p>
          <button
            type="button"
            onClick={discovery.retry}
            className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
          >
            Retry
          </button>
        </div>
      );
    }

    const route = routes.find((candidate) => candidate.id === location.routeId) ?? null;
    if (!route) {
      return shell(
        <NotFoundRoute
          routeId={location.routeId}
          firstRoute={routes[0]}
          onNavigateRoute={(routeId) =>
            navigate(patientRoutePath(patient.id, routeId))
          }
          onEditPatient={() => navigate(patientPath(patient.id))}
        />
      );
    }

    return shell(
      <PredictionRouteView
        key={routeEntryKey(patient.id, route.id)}
        route={route}
        patient={patient}
        entry={
          discovery.entries[routeEntryKey(patient.id, route.id)] ?? createRouteEntry()
        }
        onEditPatient={() => navigate(patientPath(patient.id))}
        onCalculate={(values) => void discovery.predict(route, patient.id, values)}
        onExplain={(values) => void discovery.explain(route, patient.id, values)}
        onInvalidateResult={discovery.clearResult}
        view={parseViewParam(locationState.search)}
        onViewChange={(nextView) =>
          navigate(withViewParam(patientRoutePath(patient.id, route.id), nextView))
        }
      />
    );
  }

  return shell(
    <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
      <p className="text-sm text-slate-600 dark:text-slate-300">
        This page was not found.
      </p>
      <button
        type="button"
        onClick={() => navigate(patientsPath())}
        className="bg-slate-900 text-white text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
      >
        Go to patients
      </button>
    </div>
  );
}

function NotFoundPatient({
  patientId,
  onBack
}: {
  patientId: string;
  onBack: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
      <p className="text-sm text-slate-600 dark:text-slate-300">
        Patient “{patientId}” was not found.
      </p>
      <button
        type="button"
        onClick={onBack}
        className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
      >
        Back to patients
      </button>
    </div>
  );
}

function NotFoundRoute({
  routeId,
  firstRoute,
  onNavigateRoute,
  onEditPatient
}: {
  routeId: string;
  firstRoute: PredictionRoute;
  onNavigateRoute: (routeId: string) => void;
  onEditPatient: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
      <p className="text-sm text-slate-600 dark:text-slate-300">
        Prediction route “{routeId}” was not found.
      </p>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => onNavigateRoute(firstRoute.id)}
          className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
        >
          Go to {firstRoute.label}
        </button>
        <button
          type="button"
          onClick={onEditPatient}
          className="text-sm font-medium text-slate-600 dark:text-slate-300 hover:underline"
        >
          Edit patient profile
        </button>
      </div>
    </div>
  );
}

function FullScreenMessage({ children }: { children: ReactNode }) {
  return (
    <main className="min-h-screen bg-[#faf7f5] dark:bg-slate-950 flex items-center justify-center p-8">
      <div className="text-sm text-slate-500 dark:text-slate-400 text-center max-w-md">
        {children}
      </div>
    </main>
  );
}

export default App;
