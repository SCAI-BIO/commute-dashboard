import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { InsightsCard } from "./InsightsCard";

describe("InsightsCard", () => {
  it("renders the explanation markdown with the default title", () => {
    render(<InsightsCard explanation={"**Key drivers**\n\n- PHQ-9 high"} />);
    expect(screen.getByText("AI Clinical Insights & Literature Review")).toBeInTheDocument();
    expect(screen.getByText("Key drivers")).toBeInTheDocument();
    expect(screen.getByText("PHQ-9 high")).toBeInTheDocument();
  });

  it("uses a route-provided title and shows no refresh action without a callback", () => {
    render(<InsightsCard explanation="Some text" title="Explanation" />);
    expect(screen.getByText("Explanation")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("fires onRefresh from the pill button", () => {
    const onRefresh = vi.fn();
    render(<InsightsCard explanation="text" onRefresh={onRefresh} />);
    fireEvent.click(screen.getByRole("button", { name: "Generate explanation" }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("shows the refreshing placeholder and disables the pill while refreshing", () => {
    render(<InsightsCard explanation="Some text" isRefreshing={true} onRefresh={vi.fn()} />);
    expect(screen.getByText("Updating the explanation…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Updating…" })).toBeDisabled();
  });

  it("shows an empty message when no explanation is returned", () => {
    render(<InsightsCard explanation="" />);
    expect(screen.getByText("No explanation was returned for these inputs.")).toBeInTheDocument();
  });

  it("surfaces an error message", () => {
    render(<InsightsCard explanation="text" error="boom" />);
    expect(screen.getByText("boom")).toBeInTheDocument();
  });
});
