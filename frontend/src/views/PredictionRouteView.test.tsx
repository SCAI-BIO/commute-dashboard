import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PredictionRoute } from "../api";
import {
  classificationBlock,
  cifBlock,
  jsonBlock,
  makeEntry,
  makeEnvelope,
  riskRoute,
  shapBlock,
  survivalRoute
} from "../test/fixtures";
import { PredictionRouteView } from "./PredictionRouteView";

function renderView(
  route: PredictionRoute,
  entry = makeEntry(route),
  overrides: Partial<Parameters<typeof PredictionRouteView>[0]> = {}
) {
  return render(
    <PredictionRouteView
      route={route}
      entry={entry}
      onValueChange={vi.fn()}
      onCalculate={vi.fn()}
      onExplain={vi.fn()}
      onReset={vi.fn()}
      {...overrides}
    />
  );
}

describe("PredictionRouteView", () => {
  it("renders the route's features in discovery order with widget/unit/help hints", () => {
    const { container } = renderView(riskRoute);

    const inputs = Array.from(container.querySelectorAll<HTMLInputElement | HTMLSelectElement>("input, select"));
    expect(inputs.map((input) => input.id)).toEqual([
      "feature-phq9",
      "feature-adherence",
      "feature-dose"
    ]);

    expect(screen.getByLabelText(/PHQ-9/)).toHaveAttribute("type", "range");
    expect(screen.getByLabelText(/Dose/)).toHaveAttribute("type", "number");
    expect(screen.getByLabelText("Adherence")).toHaveValue("75");
    expect(screen.getByText("Depression symptom score.")).toBeInTheDocument();
  });

  it("submits the form through Calculate and disables it while in flight", () => {
    const onCalculate = vi.fn();
    const { rerender } = renderView(riskRoute, makeEntry(riskRoute), { onCalculate });

    fireEvent.click(screen.getByRole("button", { name: "Calculate" }));
    expect(onCalculate).toHaveBeenCalledTimes(1);

    rerender(
      <PredictionRouteView
        route={riskRoute}
        entry={makeEntry(riskRoute, { predictionStatus: "loading" })}
        onValueChange={vi.fn()}
        onCalculate={onCalculate}
        onExplain={vi.fn()}
        onReset={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: "Calculating…" })).toBeDisabled();
    expect(screen.getByText("Calculating prediction…")).toBeInTheDocument();
  });

  it("renders only outputs declared by the route", () => {
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [{ type: "classification", id: "prediction", label: "Prediction", required: true }]
    };
    renderView(route, makeEntry(route, {
      prediction: makeEnvelope("risk-demo", [classificationBlock, jsonBlock]),
      predictionStatus: "success"
    }));

    expect(screen.getByText("68.0%")).toBeInTheDocument();
    expect(screen.queryByText("Raw result")).not.toBeInTheDocument();
  });

  it("shows required outputs even when missing and omits absent optional outputs", () => {
    renderView(riskRoute, makeEntry(riskRoute, {
      prediction: makeEnvelope("risk-demo", [classificationBlock]),
      predictionStatus: "success"
    }));

    expect(screen.getByText("Feature contributions")).toBeInTheDocument();
    expect(screen.getByText("This output was not returned by the route.")).toBeInTheDocument();
    expect(screen.queryByText("Explanation")).not.toBeInTheDocument();
  });

  it("uses the JSON fallback for an unknown output type", () => {
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [{ type: "mystery", id: "mystery", label: "Mystery", required: true }]
    };
    renderView(route, makeEntry(route, {
      prediction: makeEnvelope("risk-demo", [
        { type: "mystery", id: "mystery", label: "Mystery", value: { hello: "world" } }
      ]),
      predictionStatus: "success"
    }));

    expect(screen.getByTestId("json-output")).toHaveTextContent("hello");
  });

  it("shows the empty-output state when a route returns no blocks", () => {
    const route: PredictionRoute = { ...riskRoute, outputs: [] };
    renderView(route, makeEntry(route, {
      prediction: makeEnvelope("risk-demo", []),
      predictionStatus: "success"
    }));

    expect(screen.getByText("This route returned no outputs for these inputs.")).toBeInTheDocument();
  });

  it("shows and hides the explain action based on route capability", () => {
    const { unmount } = renderView(riskRoute);
    expect(screen.getByRole("button", { name: "Explain" })).toBeInTheDocument();
    unmount();

    renderView(survivalRoute);
    expect(screen.queryByRole("button", { name: "Explain" })).not.toBeInTheDocument();
  });

  it("calls onExplain from the explain action", () => {
    const onExplain = vi.fn();
    renderView(riskRoute, makeEntry(riskRoute), { onExplain });
    fireEvent.click(screen.getByRole("button", { name: "Explain" }));
    expect(onExplain).toHaveBeenCalledTimes(1);
  });

  it("renders a retryable backend error without dropping the form", () => {
    const onCalculate = vi.fn();
    renderView(
      riskRoute,
      makeEntry(riskRoute, { predictionStatus: "error", error: "Backend API error (500): boom" }),
      { onCalculate }
    );

    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByLabelText(/PHQ-9/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onCalculate).toHaveBeenCalledTimes(1);
  });

  it("renders CIF/ITE outputs for another route without assuming the first route's layout", () => {
    renderView(survivalRoute, makeEntry(survivalRoute, {
      prediction: makeEnvelope("survival-demo", [cifBlock]),
      predictionStatus: "success"
    }));

    expect(screen.getByText("Cumulative incidence — Control")).toBeInTheDocument();
    expect(screen.queryByText("68.0%")).not.toBeInTheDocument();
  });

  it("passes slider edits back with the feature id", () => {
    const onValueChange = vi.fn();
    renderView(riskRoute, makeEntry(riskRoute), { onValueChange });
    fireEvent.change(screen.getByLabelText(/PHQ-9/), { target: { value: "20" } });
    expect(onValueChange).toHaveBeenCalledWith("phq9", 20);
  });

  it("ignores an undeclared extra block when the route declares outputs", () => {
    renderView(riskRoute, makeEntry(riskRoute, {
      prediction: makeEnvelope("risk-demo", [classificationBlock, shapBlock, jsonBlock]),
      predictionStatus: "success"
    }));
    expect(screen.queryByText("Raw result")).not.toBeInTheDocument();
  });
});
