import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { OutputBlock } from "../../api";
import {
  anomalyBlock,
  cifBlock,
  classificationBlock,
  commuteRiskBlock,
  commuteShapBlock,
  counterfactualCifBlock,
  embeddingBlock,
  explanationBlock,
  iteCurveBlock,
  iteScalarBlock,
  jsonBlock,
  regressionBlock,
  scoreBlock,
  shapBlock,
  tableBlock
} from "../../test/fixtures";
import { OutputBlockView } from "./OutputRenderer";

function renderBlock(block: OutputBlock) {
  return render(<OutputBlockView block={block} />);
}

describe("output renderers", () => {
  it("renders classification label, score, and conformal summary", () => {
    renderBlock(classificationBlock);
    expect(screen.getByText("Prediction")).toBeInTheDocument();
    expect(screen.getAllByText("Resistant").length).toBeGreaterThan(0);
    expect(screen.getByText("68.0%")).toBeInTheDocument();
    expect(screen.getByText("Confidence level")).toBeInTheDocument();
    expect(screen.getByText("95%")).toBeInTheDocument();
  });

  it("renders the demo NDD risk classification with a risk gauge", () => {
    renderBlock(commuteRiskBlock);
    expect(screen.getByText("Estimated NDD risk")).toBeInTheDocument();
    expect(screen.getByText("28.0%")).toBeInTheDocument();
    expect(screen.getByText("Lower risk")).toBeInTheDocument();
    expect(screen.queryByText(/risk difference/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/COVID-19/i)).not.toBeInTheDocument();
  });

  it("renders regression value, unit, and interval", () => {
    renderBlock(regressionBlock);
    expect(screen.getByText("3.5 points")).toBeInTheDocument();
    expect(screen.getByText("Interval: 2.8 points to 4.2 points")).toBeInTheDocument();
  });

  it("renders a named score scalar and range", () => {
    renderBlock(scoreBlock);
    expect(screen.getByText("score")).toBeInTheDocument();
    expect(screen.getByText("7 points")).toBeInTheDocument();
    expect(screen.getByText("Declared range: 0 to 10")).toBeInTheDocument();
  });

  it("renders SHAP contributions through the generic chart", () => {
    renderBlock(shapBlock);
    expect(screen.getByText("PHQ-9")).toBeInTheDocument();
    expect(screen.getByText("+0.30")).toBeInTheDocument();
    expect(screen.getByText("Dose")).toBeInTheDocument();
    expect(screen.getByText("-0.20")).toBeInTheDocument();
  });

  it("renders NDD risk contributions without legacy exposure contrast fields", () => {
    renderBlock(commuteShapBlock);

    expect(
      screen.getByText("NDD risk feature contributions")
    ).toBeInTheDocument();
    expect(
      screen.getByText(/positive values raise the predicted risk/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/bars show each patient feature's contribution/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText("Family history of dementia or other neurodegenerative disease")
    ).toBeInTheDocument();
    expect(screen.getByText("Physical activity")).toBeInTheDocument();
    expect(screen.getByText("+0.18")).toBeInTheDocument();
    expect(screen.getByText("-0.07")).toBeInTheDocument();
    expect(screen.queryByText(/COVID-19/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Counterfactual contrast")).not.toBeInTheDocument();
  });

  it("renders a text explanation as markdown", () => {
    renderBlock(explanationBlock);
    expect(screen.getByText("Key drivers")).toBeInTheDocument();
    expect(screen.getByText("PHQ-9 is elevated.")).toBeInTheDocument();
  });

  it("renders embedding points in a 2D view", () => {
    renderBlock(embeddingBlock);
    expect(
      screen.getByRole("img", { name: "Embedding 2D embedding with 2 points" })
    ).toBeInTheDocument();
  });

  it("renders an explicit anomaly yes/no state", () => {
    const { unmount } = renderBlock(anomalyBlock);
    expect(screen.getByText("Anomaly detected")).toBeInTheDocument();
    unmount();

    renderBlock({ ...anomalyBlock, value: false });
    expect(screen.getByText("No anomaly detected")).toBeInTheDocument();
  });

  it("renders an accessible table", () => {
    renderBlock(tableBlock);
    const table = screen.getByRole("table", { name: "Summary table" });
    expect(table).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Group" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Treatment" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "12" })).toBeInTheDocument();
  });

  it("renders factual CIF curves with a scenario label and confidence band", () => {
    renderBlock(cifBlock);
    expect(screen.getByText("Cumulative incidence — Control")).toBeInTheDocument();
    expect(screen.getByTestId("cif-curve")).toBeInTheDocument();
    expect(screen.getByText("Factual CIF")).toBeInTheDocument();
    expect(screen.getByText("Confidence interval")).toBeInTheDocument();
  });

  it("renders counterfactual CIF curves visually distinguished from the factual curve", () => {
    renderBlock(counterfactualCifBlock);
    expect(screen.getByText("Counterfactual incidence — Treatment")).toBeInTheDocument();
    expect(screen.getByTestId("counterfactual-cif-curve")).toBeInTheDocument();
    expect(screen.getByText("Counterfactual CIF")).toBeInTheDocument();
  });

  it("renders a scalar ITE with a contrast label and confidence interval", () => {
    renderBlock(iteScalarBlock);
    expect(screen.getByText("Contrast: Treatment vs control")).toBeInTheDocument();
    expect(screen.getByText("-0.12 probability")).toBeInTheDocument();
    expect(screen.getByText(/95% CI/)).toBeInTheDocument();
    expect(screen.queryByTestId("ite-difference-curve")).not.toBeInTheDocument();
  });

  it("renders the ITE difference curve when time/difference are present", () => {
    renderBlock(iteCurveBlock);
    expect(screen.getByText("Contrast: Treatment vs control")).toBeInTheDocument();
    expect(screen.getByTestId("ite-difference-curve")).toBeInTheDocument();
    expect(screen.getByText("Difference over time")).toBeInTheDocument();
  });

  it("renders a labeled JSON block for json outputs", () => {
    renderBlock(jsonBlock);
    expect(screen.getByText("Raw result")).toBeInTheDocument();
    expect(screen.getByTestId("json-output")).toHaveTextContent("anything");
  });

  it("uses the JSON fallback for unknown output types instead of crashing", () => {
    renderBlock({ type: "future_type", id: "future", label: "Future", value: { x: 1 } });
    expect(screen.getByTestId("json-output")).toHaveTextContent("\"x\": 1");
  });

  it("falls back to JSON when a known renderer's value shape is unusable", () => {
    renderBlock({ ...regressionBlock, value: "not-an-object" });
    expect(screen.getByTestId("json-output")).toHaveTextContent("not-an-object");
  });

  it("ignores extra value fields and tolerates missing optional fields", () => {
    renderBlock({
      ...classificationBlock,
      value: { label: "Responsive", score: 0.2, extra: { ignored: true } }
    });
    expect(screen.getByText("20.0%")).toBeInTheDocument();
    expect(screen.queryByText("Confidence level")).not.toBeInTheDocument();
  });

  it("falls back to JSON when a classification score is missing", () => {
    renderBlock({ ...classificationBlock, value: { label: "Resistant" } });
    expect(screen.getByTestId("json-output")).toBeInTheDocument();
  });

  it("renders a CIF curve without an optional confidence band", () => {
    renderBlock({
      ...cifBlock,
      value: { time: [0, 6], values: [0, 0.2] }
    });
    expect(screen.getByTestId("cif-curve")).toBeInTheDocument();
    expect(screen.queryByText("Confidence interval")).not.toBeInTheDocument();
  });
});
