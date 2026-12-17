import { useCallback, useEffect, useState, type ReactNode } from "react";

import type { PredictionRoute } from "./api";
import { AppShell } from "./components/AppShell";
import { ThemeProvider } from "./context/ThemeContext";
import { useAuth } from "./hooks/useAuth";
import { createRouteEntry, usePredictionRoutes } from "./hooks/usePredictionRoutes";
import { isLegacyResultPath, parseResultRouteId, resultPath } from "./lib/auth";
import { LoginView } from "./views/LoginView";
import { PredictionRouteView } from "./views/PredictionRouteView";
import "./App.css";

/**
 * Top-level orchestrator. Data flows are deliberately limited to auth, route
 * discovery, and the discovered prediction routes; there are no hard-coded
 * route ids, feature names, or output layouts below.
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
  const discoveryEnabled = auth.authChecked && auth.isAuthenticated;
  const discovery = usePredictionRoutes(discoveryEnabled);

  const [pathname, setPathname] = useState(() => window.location.pathname);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((routeId: string) => {
    const path = resultPath(routeId);
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    setPathname(path);
  }, []);

  const requestedRouteId = parseResultRouteId(pathname);
  const legacyPath = isLegacyResultPath(pathname);
  const discoveryState = discovery.discovery;
  const routes = discoveryState.status === "ready" ? discoveryState.routes : [];
  const defaultRouteId =
    discoveryState.status === "ready" ? discoveryState.defaultRouteId : null;

  // Root and legacy role paths redirect to the first enabled route. Keeping this
  // client-side avoids requiring a server rewrite for the old paths.
  useEffect(() => {
    if (discoveryState.status !== "ready" || defaultRouteId === null) return;
    if (requestedRouteId === null || legacyPath) {
      const path = resultPath(defaultRouteId);
      if (window.location.pathname !== path) {
        window.history.replaceState({}, "", path);
      }
      setPathname(path);
    }
  }, [discoveryState.status, defaultRouteId, requestedRouteId, legacyPath]);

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

  if (discoveryState.status === "idle" || discoveryState.status === "loading") {
    return <FullScreenMessage>Loading prediction routes…</FullScreenMessage>;
  }

  if (discoveryState.status === "error") {
    return (
      <FullScreenMessage>
        <span className="block font-semibold text-slate-900 dark:text-slate-100">
          Prediction routes unavailable.
        </span>
        <span className="mt-1 block">{discoveryState.message}</span>
        <button
          type="button"
          onClick={discovery.retry}
          className="mt-4 bg-slate-900 text-white text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
        >
          Retry
        </button>
      </FullScreenMessage>
    );
  }

  if (routes.length === 0) {
    return (
      <FullScreenMessage>
        <span className="block font-semibold text-slate-900 dark:text-slate-100">
          No prediction routes are enabled.
        </span>
        <span className="mt-1 block">Ask an administrator to enable a prediction route.</span>
        <button
          type="button"
          onClick={discovery.retry}
          className="mt-4 bg-slate-900 text-white text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
        >
          Retry
        </button>
      </FullScreenMessage>
    );
  }

  const effectiveRouteId =
    requestedRouteId !== null && !legacyPath ? requestedRouteId : defaultRouteId;
  const selectedRoute = routes.find((route) => route.id === effectiveRouteId) ?? null;

  return (
    <AppShell
      routes={routes}
      activeRouteId={selectedRoute?.id ?? null}
      onNavigate={navigate}
      onLogout={auth.authRequired ? auth.signOut : undefined}
    >
      {selectedRoute ? (
        <RoutePage
          route={selectedRoute}
          entry={discovery.entries[selectedRoute.id] ?? createRouteEntry(selectedRoute)}
          onValueChange={(featureId, value) =>
            discovery.updateValue(selectedRoute.id, featureId, value)
          }
          onCalculate={() => void discovery.predict(selectedRoute)}
          onExplain={() => void discovery.explain(selectedRoute)}
          onReset={() => discovery.resetValues(selectedRoute)}
        />
      ) : (
        <NotFound
          routeId={requestedRouteId ?? ""}
          firstRoute={routes[0]}
          onNavigate={navigate}
        />
      )}
    </AppShell>
  );
}

function RoutePage({
  route,
  entry,
  onValueChange,
  onCalculate,
  onExplain,
  onReset
}: {
  route: PredictionRoute;
  entry: ReturnType<typeof createRouteEntry>;
  onValueChange: (featureId: string, value: number) => void;
  onCalculate: () => void;
  onExplain: () => void;
  onReset: () => void;
}) {
  return (
    <PredictionRouteView
      route={route}
      entry={entry}
      onValueChange={onValueChange}
      onCalculate={onCalculate}
      onExplain={onExplain}
      onReset={onReset}
    />
  );
}

function NotFound({
  routeId,
  firstRoute,
  onNavigate
}: {
  routeId: string;
  firstRoute: PredictionRoute;
  onNavigate: (routeId: string) => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
      <p className="text-sm text-slate-600 dark:text-slate-300">
        Prediction route “{routeId}” was not found.
      </p>
      <a
        href={resultPath(firstRoute.id)}
        onClick={(event) => {
          event.preventDefault();
          onNavigate(firstRoute.id);
        }}
        className="bg-slate-900 text-white text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
      >
        Go to {firstRoute.label}
      </a>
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
