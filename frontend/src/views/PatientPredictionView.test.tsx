import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { OutputBlock, PredictionEnvelope, PredictionRoute } from "../api";
import {
  classificationBlock,
  factualRiskRoute,
  makeEnvelope,
  makePatient,
  maxPatient,
  patientGuidanceRoute
} from "../test/fixtures";
import { PatientPredictionView } from "./PatientPredictionView";

function cardFor(title: string): HTMLElement {
  const heading = screen.getByRole("heading", { name: title });
  const card = heading.closest("article");
  if (!card) throw new Error(`No card found for ${title}`);
  return card;
}

function itemLabels(title: string): (string | null | undefined)[] {
  return within(cardFor(title))
    .getAllByRole("listitem")
    .map((item) => item.querySelector("p")?.textContent);
}

function shapEnvelope(
  route: PredictionRoute,
  entries: unknown[],
  extraOutputs: OutputBlock[] = []
): PredictionEnvelope {
  const shapDescriptor = (route.outputs ?? []).find((output) => output.type === "shap");
  return makeEnvelope(
    route.id,
    [
      {
        type: "shap",
        id: shapDescriptor?.id ?? "shap",
        label: shapDescriptor?.label ?? "Contributions",
        value: entries
      },
      ...extraOutputs
    ],
    { disclaimer: "Demo disclaimer from the route envelope." }
  );
}

function renderPatientView(
  route: PredictionRoute,
  envelope: PredictionEnvelope | null,
  overrides: Partial<Parameters<typeof PatientPredictionView>[0]> = {}
) {
  return render(
    <PatientPredictionView
      route={route}
      patient={maxPatient}
      envelope={envelope}
      predictionStatus="success"
      error={null}
      onRetry={vi.fn()}
      {...overrides}
    />
  );
}

describe("PatientPredictionView", () => {
  it("renders greeting, route content, factor cards, and disclaimer without raw SHAP values", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        {
          feature_id: "alpha",
          feature_label: "Alpha",
          selected_value_label: "12 units",
          shap_value: 0.4,
          direction: "lowers"
        },
        {
          feature_id: "beta",
          feature_label: "Beta",
          selected_value_label: "Yes",
          shap_value: -0.3,
          direction: "raises"
        }
      ])
    );

    expect(screen.getByRole("heading", { name: "Welcome, Max." })).toBeInTheDocument();
    expect(
      screen.getByText("This is the route's plain-language introduction.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("This route reports a demonstration score for your profile.")
    ).toBeInTheDocument();
    expect(screen.getByText("Demo disclaimer from the route envelope.")).toBeInTheDocument();

    const strengths = cardFor("Your Strengths");
    expect(within(strengths).getByText("Beta")).toBeInTheDocument();
    expect(within(strengths).getByText("Yes")).toBeInTheDocument();
    expect(
      within(strengths).getByText("Beta is associated with a lower demo score.")
    ).toBeInTheDocument();
    expect(
      within(strengths).queryByText("Beta is associated with a higher demo score.")
    ).not.toBeInTheDocument();

    const actionItems = cardFor("Action Items");
    expect(within(actionItems).getByText("Alpha")).toBeInTheDocument();
    expect(within(actionItems).getByText("12 units")).toBeInTheDocument();
    expect(
      within(actionItems).getByText("Alpha is associated with a higher demo score.")
    ).toBeInTheDocument();
    expect(
      within(actionItems).queryByText("Alpha is associated with a lower demo score.")
    ).not.toBeInTheDocument();

    // Raw SHAP values are not rendered in the patient view.
    expect(screen.queryByText("+0.40")).not.toBeInTheDocument();
    expect(screen.queryByText("+0.4")).not.toBeInTheDocument();
  });

  it("styles Your Strengths green and Action Items red with matching headers, chips, and icons", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "alpha", shap_value: 0.2 },
        { feature_id: "beta", shap_value: -0.2 }
      ])
    );

    const strengths = cardFor("Your Strengths");
    const strengthsHeader = strengths.querySelector("header");
    const strengthsChip = strengths.querySelector("li > span");
    expect(strengthsHeader).toHaveClass(
      "bg-emerald-100",
      "text-emerald-800",
      "dark:bg-emerald-900/50",
      "dark:text-emerald-200"
    );
    expect(strengthsHeader?.querySelector("svg")).toHaveClass(
      "text-emerald-800",
      "dark:text-emerald-300"
    );
    expect(strengthsChip).toHaveClass(
      "bg-emerald-100",
      "text-emerald-800",
      "dark:bg-emerald-900/50",
      "dark:text-emerald-200"
    );
    expect(strengthsChip?.querySelector("svg")).toBeInTheDocument();

    const actionItems = cardFor("Action Items");
    const actionHeader = actionItems.querySelector("header");
    const actionChip = actionItems.querySelector("li > span");
    expect(actionHeader).toHaveClass(
      "bg-red-300/70",
      "text-red-900",
      "dark:bg-red-900/50",
      "dark:text-red-200"
    );
    expect(actionHeader?.querySelector("svg")).toHaveClass(
      "text-red-900",
      "dark:text-red-300"
    );
    expect(actionChip).toHaveClass(
      "bg-red-300/70",
      "text-red-900",
      "dark:bg-red-900/50",
      "dark:text-red-200"
    );
    expect(actionChip?.querySelector("svg")).toBeInTheDocument();
  });

  it("filters out ineligible entries before applying the top-three limits", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        // Winning positive values, but missing positive guidance.
        { feature_id: "delta", shap_value: 0.9 },
        { feature_id: "zeta", shap_value: 0.8 },
        // Eligible top three positives.
        { feature_id: "beta", shap_value: 0.5 },
        { feature_id: "gamma", shap_value: 0.3 },
        { feature_id: "iota", shap_value: 0.2 },
        // Eligible but below the top-three limit.
        { feature_id: "kappa", shap_value: 0.1 },
        // Winning negative magnitude, but missing negative guidance.
        { feature_id: "epsilon", shap_value: -0.6 },
        // Eligible negative entries.
        { feature_id: "theta", shap_value: -0.5 },
        { feature_id: "eta", shap_value: -0.4 },
        { feature_id: "alpha", shap_value: -0.3 }
      ])
    );

    expect(itemLabels("Your Strengths")).toEqual(["Theta", "Eta", "Alpha"]);
    expect(itemLabels("Action Items")).toEqual(["Beta", "Gamma", "Iota"]);
  });

  it("uses the shap_value sign over a conflicting direction field and excludes zero values", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        {
          feature_id: "alpha",
          selected_value_label: "High",
          shap_value: 0.2,
          direction: "lowers"
        },
        {
          feature_id: "beta",
          selected_value_label: "Low",
          shap_value: -0.2,
          direction: "raises"
        },
        {
          feature_id: "gamma",
          selected_value_label: "Zero",
          shap_value: 0,
          direction: "raises"
        }
      ])
    );

    expect(within(cardFor("Action Items")).getByText("Alpha")).toBeInTheDocument();
    expect(
      within(cardFor("Action Items")).getByText(
        "Alpha is associated with a higher demo score."
      )
    ).toBeInTheDocument();
    expect(within(cardFor("Your Strengths")).getByText("Beta")).toBeInTheDocument();
    expect(
      within(cardFor("Your Strengths")).getByText(
        "Beta is associated with a lower demo score."
      )
    ).toBeInTheDocument();
    expect(screen.queryByText("Gamma")).not.toBeInTheDocument();
    expect(screen.queryByText("Zero")).not.toBeInTheDocument();
  });

  it("breaks ties deterministically by feature id after guidance filtering", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "theta", shap_value: 0.2 },
        { feature_id: "alpha", shap_value: 0.2 },
        { feature_id: "gamma", shap_value: 0.2 },
        { feature_id: "beta", shap_value: 0.2 },
        { feature_id: "zeta", shap_value: -0.2 },
        { feature_id: "epsilon", shap_value: -0.2 },
        { feature_id: "delta", shap_value: -0.2 },
        { feature_id: "eta", shap_value: -0.2 },
        { feature_id: "iota", shap_value: -0.2 },
        { feature_id: "kappa", shap_value: -0.2 }
      ])
    );

    expect(itemLabels("Your Strengths")).toEqual(["Delta", "Eta", "Iota"]);
    expect(itemLabels("Action Items")).toEqual(["Alpha", "Beta", "Gamma"]);
  });

  it("excludes features lacking direction-specific text from the affected card only", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "alpha", shap_value: 0.2 },
        { feature_id: "beta", shap_value: -0.1 },
        // Negative-only guidance cannot place this feature under Action Items.
        { feature_id: "delta", selected_value_label: "Delta value", shap_value: 0.3 },
        // Positive-only guidance cannot place this feature under Your Strengths.
        { feature_id: "epsilon", selected_value_label: "Epsilon value", shap_value: -0.2 },
        // No guidance means the feature appears in neither card.
        { feature_id: "zeta", selected_value_label: "Zeta value", shap_value: 0.4 }
      ])
    );

    const strengths = cardFor("Your Strengths");
    const actionItems = cardFor("Action Items");
    expect(within(strengths).getByText("Beta")).toBeInTheDocument();
    expect(within(strengths).queryByText("Epsilon")).not.toBeInTheDocument();
    expect(within(strengths).queryByText("Zeta")).not.toBeInTheDocument();
    expect(within(actionItems).getByText("Alpha")).toBeInTheDocument();
    expect(within(actionItems).queryByText("Delta")).not.toBeInTheDocument();
    expect(within(actionItems).queryByText("Zeta")).not.toBeInTheDocument();
    expect(screen.queryByText("Delta")).not.toBeInTheDocument();
    expect(screen.queryByText("Epsilon")).not.toBeInTheDocument();
    expect(screen.queryByText("Zeta")).not.toBeInTheDocument();

    // No description-less cards or placeholders are rendered.
    const items = [
      ...strengths.querySelectorAll("li"),
      ...actionItems.querySelectorAll("li")
    ];
    expect(items).toHaveLength(2);
    for (const item of items) {
      expect(item.textContent).toMatch(/associated with/i);
      expect(item.querySelectorAll("p")).toHaveLength(2);
    }
  });

  it("allows a one-direction feature in its matching card", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "delta", shap_value: -0.2 },
        { feature_id: "epsilon", shap_value: 0.2 }
      ])
    );

    expect(within(cardFor("Your Strengths")).getByText("Delta")).toBeInTheDocument();
    expect(
      within(cardFor("Your Strengths")).getByText(
        "Delta is associated with a lower demo score."
      )
    ).toBeInTheDocument();
    expect(within(cardFor("Action Items")).getByText("Epsilon")).toBeInTheDocument();
    expect(
      within(cardFor("Action Items")).getByText(
        "Epsilon is associated with a higher demo score."
      )
    ).toBeInTheDocument();
  });

  it("falls back safely when the patient first name is unavailable", () => {
    const patient = makePatient({ first_name: "  ", last_name: "Doe" });
    const { rerender } = renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [{ feature_id: "alpha", shap_value: 0.2 }]),
      { patient }
    );

    expect(screen.getByRole("heading", { name: "Welcome, Doe." })).toBeInTheDocument();

    rerender(
      <PatientPredictionView
        route={patientGuidanceRoute}
        patient={makePatient({ first_name: "", last_name: "" })}
        envelope={shapEnvelope(patientGuidanceRoute, [])}
        predictionStatus="success"
        error={null}
        onRetry={vi.fn()}
      />
    );
    expect(screen.getByRole("heading", { name: "Welcome." })).toBeInTheDocument();
  });

  it("shows the explicit empty state only when no eligible entries remain", () => {
    const { unmount } = renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "alpha", shap_value: 0 },
        { feature_id: "beta", shap_value: 0 }
      ])
    );

    expect(screen.getByText("No factors identified.")).toBeInTheDocument();
    unmount();

    const filteredOut = renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "delta", shap_value: 0.2 },
        { feature_id: "epsilon", shap_value: -0.2 },
        { feature_id: "zeta", shap_value: 0.3 }
      ])
    );
    expect(screen.getByText("No factors identified.")).toBeInTheDocument();
    expect(screen.queryByText("Delta")).not.toBeInTheDocument();
    expect(screen.queryByText("Epsilon")).not.toBeInTheDocument();
    expect(screen.queryByText("Zeta")).not.toBeInTheDocument();
    filteredOut.unmount();

    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [{ feature_id: "alpha", shap_value: 0.3 }])
    );
    expect(screen.queryByText("No factors identified.")).not.toBeInTheDocument();
    expect(cardFor("Action Items")).toBeInTheDocument();
  });

  it("works for a non-risk-difference SHAP basis with a factual-risk classification output", () => {
    const route = factualRiskRoute;
    const factualRiskBlock: OutputBlock = {
      ...classificationBlock,
      id: "factual_risk",
      label: "Predicted factual risk",
      value: { label: "Elevated", score: 0.4 }
    };
    renderPatientView(
      route,
      shapEnvelope(
        route,
        [
          {
            feature_id: "alpha",
            feature_label: "Alpha",
            selected_value_label: "Alpha value",
            shap_value: 0.25
          },
          {
            feature_id: "beta",
            feature_label: "Beta",
            selected_value_label: "Beta value",
            shap_value: -0.15
          }
        ],
        [factualRiskBlock]
      )
    );

    expect(cardFor("Your Strengths")).toHaveTextContent("Beta");
    expect(cardFor("Your Strengths")).toHaveTextContent(
      "Beta is associated with a lower demo score."
    );
    expect(cardFor("Action Items")).toHaveTextContent("Alpha");
    expect(cardFor("Action Items")).toHaveTextContent(
      "Alpha is associated with a higher demo score."
    );
  });

  it("works for a SHAP-only envelope with no classification output at all", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        {
          feature_id: "eta",
          selected_value_label: "Eta value",
          shap_value: 0.35
        }
      ])
    );

    expect(cardFor("Action Items")).toHaveTextContent("Eta");
    expect(cardFor("Action Items")).toHaveTextContent(
      "Eta is associated with a higher demo score."
    );
  });

  it("shows a retryable prediction error", () => {
    const onRetry = vi.fn();
    renderPatientView(patientGuidanceRoute, null, {
      predictionStatus: "error",
      error: "Prediction unavailable.",
      onRetry
    });

    expect(screen.getByRole("alert")).toHaveTextContent("Prediction unavailable.");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
