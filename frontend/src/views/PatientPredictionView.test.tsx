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

  it("shows top three positive by shap_value and top three negative by absolute shap_value", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "alpha", shap_value: 0.1 },
        { feature_id: "beta", shap_value: 0.5 },
        { feature_id: "gamma", shap_value: 0.3 },
        { feature_id: "delta", shap_value: 0.4 },
        { feature_id: "epsilon", shap_value: -0.2 },
        { feature_id: "zeta", shap_value: -0.6 },
        { feature_id: "eta", shap_value: -0.4 },
        { feature_id: "theta", shap_value: -0.5 }
      ])
    );

    const strengthItems = within(cardFor("Your Strengths")).getAllByRole("listitem");
    expect(strengthItems.map((item) => item.querySelector("p")?.textContent)).toEqual([
      "Zeta",
      "Theta",
      "Eta"
    ]);
    const actionItems = within(cardFor("Action Items")).getAllByRole("listitem");
    expect(actionItems.map((item) => item.querySelector("p")?.textContent)).toEqual([
      "Beta",
      "Delta",
      "Gamma"
    ]);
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
    expect(
      within(cardFor("Your Strengths")).getByText("Beta")
    ).toBeInTheDocument();
    expect(
      within(cardFor("Your Strengths")).getByText(
        "Beta is associated with a lower demo score."
      )
    ).toBeInTheDocument();
    expect(screen.queryByText("Gamma")).not.toBeInTheDocument();
    expect(screen.queryByText("Zero")).not.toBeInTheDocument();
  });

  it("breaks ties deterministically by feature id", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "theta", shap_value: 0.2 },
        { feature_id: "alpha", shap_value: 0.2 },
        { feature_id: "gamma", shap_value: 0.2 },
        { feature_id: "beta", shap_value: 0.2 },
        { feature_id: "zeta", shap_value: -0.2 },
        { feature_id: "delta", shap_value: -0.2 },
        { feature_id: "epsilon", shap_value: -0.2 },
        { feature_id: "eta", shap_value: -0.2 }
      ])
    );

    const strengthItems = within(cardFor("Your Strengths")).getAllByRole("listitem");
    expect(strengthItems.map((item) => item.querySelector("p")?.textContent)).toEqual([
      "Delta",
      "Epsilon",
      "Eta"
    ]);
    const actionItems = within(cardFor("Action Items")).getAllByRole("listitem");
    expect(actionItems.map((item) => item.querySelector("p")?.textContent)).toEqual([
      "Alpha",
      "Beta",
      "Gamma"
    ]);
  });

  it("still lists features with missing direction-specific text and omits the description element", () => {
    renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        {
          feature_id: "delta",
          selected_value_label: "Delta value",
          shap_value: 0.2
        },
        {
          feature_id: "epsilon",
          selected_value_label: "Epsilon value",
          shap_value: -0.2
        },
        {
          feature_id: "zeta",
          selected_value_label: "Zeta value",
          shap_value: 0.3
        }
      ])
    );

    const actionItems = cardFor("Action Items");
    const deltaItem = within(actionItems)
      .getByText("Delta")
      .closest("li") as HTMLElement;
    expect(within(deltaItem).getByText("Delta value")).toBeInTheDocument();
    expect(
      within(actionItems).queryByText("Delta is associated with a lower demo score.")
    ).not.toBeInTheDocument();
    expect(deltaItem.querySelectorAll("p")).toHaveLength(2);

    const zetaItem = within(actionItems)
      .getByText("Zeta")
      .closest("li") as HTMLElement;
    expect(within(zetaItem).getByText("Zeta value")).toBeInTheDocument();
    expect(zetaItem.querySelectorAll("p")).toHaveLength(2);

    const strengths = cardFor("Your Strengths");
    const epsilonItem = within(strengths)
      .getByText("Epsilon")
      .closest("li") as HTMLElement;
    expect(within(epsilonItem).getByText("Epsilon value")).toBeInTheDocument();
    expect(
      within(strengths).queryByText("Epsilon is associated with a higher demo score.")
    ).not.toBeInTheDocument();
    expect(epsilonItem.querySelectorAll("p")).toHaveLength(2);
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

  it("shows the explicit empty state only when there are no positive or negative entries", () => {
    const { unmount } = renderPatientView(
      patientGuidanceRoute,
      shapEnvelope(patientGuidanceRoute, [
        { feature_id: "alpha", shap_value: 0 },
        { feature_id: "beta", shap_value: 0 }
      ])
    );

    expect(screen.getByText("No factors identified.")).toBeInTheDocument();
    unmount();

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
