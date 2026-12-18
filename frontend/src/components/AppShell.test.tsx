import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ThemeProvider } from "../context/ThemeContext";
import { riskRoute, survivalRoute } from "../test/fixtures";
import { AppShell } from "./AppShell";

vi.mock("./VersionBadge", () => ({ VersionBadge: () => <span>v-test</span> }));

const routes = [riskRoute, survivalRoute];

function renderShell(props: Partial<Parameters<typeof AppShell>[0]> = {}) {
  return render(
    <ThemeProvider>
      <AppShell
        routes={routes}
        routeDiscoveryStatus="ready"
        onNavigatePatients={vi.fn()}
        onNavigateRoute={vi.fn()}
        {...props}
      >
        <p>Body content</p>
      </AppShell>
    </ThemeProvider>
  );
}

describe("AppShell", () => {
  afterEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("renders the children and one discovery-ordered nav item per route", () => {
    renderShell();
    expect(screen.getByText("Body content")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Prediction routes" });
    const items = within(nav).getAllByRole("button");
    expect(items.map((item) => item.textContent)).toEqual(["Risk demo", "Survival demo"]);
  });

  it("navigates with the route id when a nav item is clicked", () => {
    const onNavigateRoute = vi.fn();
    renderShell({ onNavigateRoute });
    fireEvent.click(screen.getByRole("button", { name: "Survival demo" }));
    expect(onNavigateRoute).toHaveBeenCalledWith("survival-demo");
  });

  it("marks the active route with aria-current", () => {
    renderShell({ activeRouteId: "survival-demo", activeSection: "route" });
    expect(screen.getByRole("button", { name: "Survival demo" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "Risk demo" })).not.toHaveAttribute("aria-current");
  });

  it("navigates to the patient list and marks it active", () => {
    const onNavigatePatients = vi.fn();
    renderShell({ onNavigatePatients, activeSection: "patients" });
    fireEvent.click(screen.getByRole("button", { name: "Patients" }));
    expect(onNavigatePatients).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Patients" })).toHaveAttribute("aria-current", "page");
  });

  it("shows the selected patient and a link to the profile", () => {
    const onNavigatePatient = vi.fn();
    renderShell({
      selectedPatientId: "patient-max",
      selectedPatientName: "Max Mustermann",
      onNavigatePatient
    });
    expect(screen.getByText("Max Mustermann")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "View profile" }));
    expect(onNavigatePatient).toHaveBeenCalledTimes(1);
  });

  it("shows the patient prompt and route loading/error/empty states", () => {
    const { rerender } = renderShell();
    expect(screen.getByText(/None\. Choose a patient/)).toBeInTheDocument();

    rerender(
      <ThemeProvider>
        <AppShell
          routes={[]}
          routeDiscoveryStatus="loading"
          onNavigatePatients={vi.fn()}
          onNavigateRoute={vi.fn()}
        >
          <p>Body content</p>
        </AppShell>
      </ThemeProvider>
    );
    expect(screen.getByText("Loading routes…")).toBeInTheDocument();

    rerender(
      <ThemeProvider>
        <AppShell
          routes={[]}
          routeDiscoveryStatus="error"
          routeDiscoveryError="connection refused"
          onRetryRoutes={vi.fn()}
          onNavigatePatients={vi.fn()}
          onNavigateRoute={vi.fn()}
        >
          <p>Body content</p>
        </AppShell>
      </ThemeProvider>
    );
    expect(screen.getByText("connection refused")).toBeInTheDocument();

    rerender(
      <ThemeProvider>
        <AppShell
          routes={[]}
          routeDiscoveryStatus="ready"
          onNavigatePatients={vi.fn()}
          onNavigateRoute={vi.fn()}
        >
          <p>Body content</p>
        </AppShell>
      </ThemeProvider>
    );
    expect(screen.getByText("No prediction routes are enabled.")).toBeInTheDocument();
  });

  it("only renders the sign-out control when onLogout is supplied", () => {
    const { unmount } = renderShell();
    expect(screen.queryByRole("button", { name: /Sign out/ })).not.toBeInTheDocument();
    unmount();

    const onLogout = vi.fn();
    renderShell({ onLogout });
    fireEvent.click(screen.getByRole("button", { name: /Sign out/ }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("toggles the theme from the top bar", () => {
    renderShell();
    const toggle = screen.getByRole("button", { name: "Toggle dark mode" });
    expect(toggle).toHaveTextContent("Dark mode");
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: "Toggle dark mode" })).toHaveTextContent("Light mode");
    expect(document.documentElement).toHaveClass("dark");
  });

  it("does not render legacy hard-coded result destinations", () => {
    renderShell();
    expect(screen.queryByText("Medical View")).not.toBeInTheDocument();
    expect(screen.queryByText("Scientific View")).not.toBeInTheDocument();
    expect(screen.queryByText("Patient View")).not.toBeInTheDocument();
    expect(screen.queryByText("Patient Overview")).not.toBeInTheDocument();
  });
});
