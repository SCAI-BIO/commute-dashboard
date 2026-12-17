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
      <AppShell routes={routes} onNavigate={vi.fn()} {...props}>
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
    const onNavigate = vi.fn();
    renderShell({ onNavigate });
    fireEvent.click(screen.getByRole("button", { name: "Survival demo" }));
    expect(onNavigate).toHaveBeenCalledWith("survival-demo");
  });

  it("marks the active route with aria-current", () => {
    renderShell({ activeRouteId: "survival-demo" });
    expect(screen.getByRole("button", { name: "Survival demo" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "Risk demo" })).not.toHaveAttribute("aria-current");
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
    expect(screen.queryByText("Add New Patient")).not.toBeInTheDocument();
  });
});
