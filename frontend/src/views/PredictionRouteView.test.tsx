import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PatientRouteInputs, PredictionRoute } from "../api";
import {
  anomalyBlock,
  cifBlock,
  classificationBlock,
  jsonBlock,
  makeEntry,
  makeEnvelope,
  makePatient,
  makeRouteInputs,
  maxPatient,
  patientGuidanceRoute,
  riskInputs,
  riskRoute,
  shapBlock,
  survivalRoute
} from "../test/fixtures";
import { PredictionRouteView } from "./PredictionRouteView";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function installInputsFetch(
  inputs: PatientRouteInputs | (() => Response)
) {
  const fetchMock = vi.fn(async () => {
    if (typeof inputs === "function") return inputs();
    return json(inputs);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderView(
  route: PredictionRoute,
  entry = makeEntry(route),
  overrides: Partial<Parameters<typeof PredictionRouteView>[0]> = {}
) {
  return render(
    <PredictionRouteView
      route={route}
      patient={maxPatient}
      entry={entry}
      onEditPatient={vi.fn()}
      onCalculate={vi.fn()}
      onExplain={vi.fn()}
      onInvalidateResult={vi.fn()}
      {...overrides}
    />
  );
}

beforeEach(() => {
  window.history.pushState({}, "", "/");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PredictionRouteView", () => {
  it("renders only the resolver's subset and no per-route input controls", async () => {
    installInputsFetch(riskInputs());
    const { container } = renderView(riskRoute);

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.getByText("PHQ-9")).toBeInTheDocument();
    expect(screen.getByText("12 points")).toBeInTheDocument();
    expect(screen.getByText("Adherence")).toBeInTheDocument();
    expect(screen.getByText("Moderate")).toBeInTheDocument();
    expect(screen.getByText("100 mg/day")).toBeInTheDocument();

    // No FeatureField widgets and no route form fallback.
    expect(container.querySelectorAll("input, select, textarea")).toHaveLength(0);
    expect(screen.queryByText("Depression symptom score.")).not.toBeInTheDocument();
  });

  it("calculates automatically with exactly the resolved patient values", async () => {
    installInputsFetch(riskInputs());
    const onCalculate = vi.fn();
    renderView(riskRoute, makeEntry(riskRoute), { onCalculate });

    await screen.findByText("Resolved from the patient record");
    await waitFor(() =>
      expect(onCalculate).toHaveBeenCalledWith({ phq9: 12, adherence: 75, dose: 100 })
    );
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
  });

  it("lists missing required inputs, links to the profile, and does not calculate", async () => {
    installInputsFetch(
      makeRouteInputs(
        "risk-demo",
        maxPatient.id,
        { phq9: 12, dose: 100 },
        {
          missing: [{ feature_id: "adherence", label: "Adherence", required: true }],
          sources: {
            phq9: { kind: "patient_feature", id: "phq9" },
            dose: { kind: "patient_feature", id: "dose" }
          }
        }
      )
    );
    const onEditPatient = vi.fn();
    const onCalculate = vi.fn();
    renderView(riskRoute, makeEntry(riskRoute), { onEditPatient, onCalculate });

    expect(await screen.findByText("Missing inputs")).toBeInTheDocument();
    expect(screen.getByText("Adherence")).toBeInTheDocument();
    expect(screen.getByText("required")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
    expect(onCalculate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Edit patient profile" }));
    expect(onEditPatient).toHaveBeenCalledTimes(1);
  });

  it("shows optional missing inputs separately and never invents a default", async () => {
    installInputsFetch(
      makeRouteInputs(
        "risk-demo",
        maxPatient.id,
        { phq9: 12, adherence: 75 },
        {
          missing: [{ feature_id: "dose", label: "Dose", required: false }],
          sources: {
            phq9: { kind: "patient_feature", id: "phq9" },
            adherence: { kind: "patient_feature", id: "adherence" }
          }
        }
      )
    );
    const onCalculate = vi.fn();
    renderView(riskRoute, makeEntry(riskRoute), { onCalculate });

    expect(await screen.findByText(/optional; no value resolved/)).toBeInTheDocument();
    // /predict requires every declared feature; the view does not substitute a default.
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
    expect(onCalculate).not.toHaveBeenCalled();
  });

  it("handles a route without patient input mappings without a per-route form", async () => {
    installInputsFetch(() =>
      json({ detail: "Prediction route 'risk-demo' does not declare patient input mappings." }, 404)
    );
    const { container } = renderView(riskRoute);

    expect(await screen.findByText("This route does not declare patient inputs.")).toBeInTheDocument();
    expect(screen.getByText(/no per-route form fallback/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
    expect(container.querySelectorAll("input, select, textarea")).toHaveLength(0);
  });

  it("shows a retryable resolver error", async () => {
    let attempts = 0;
    installInputsFetch(() => {
      attempts += 1;
      return attempts === 1
        ? json({ detail: "Resolver unavailable." }, 500)
        : json(riskInputs());
    });
    renderView(riskRoute);

    expect(await screen.findByRole("alert")).toHaveTextContent("Resolver unavailable.");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(attempts).toBe(2);
  });

  it("does not render a calculate action while inputs are loading", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    const { container } = renderView(riskRoute);
    expect(screen.getByText("Loading resolved patient inputs…")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
    expect(container.querySelectorAll("input, select, textarea")).toHaveLength(0);
  });

  it("renders only outputs declared by the route", async () => {
    installInputsFetch(riskInputs());
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [{ type: "classification", id: "prediction", label: "Prediction", required: true }]
    };
    renderView(
      route,
      makeEntry(route, {
        prediction: makeEnvelope("risk-demo", [classificationBlock, jsonBlock]),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("68.0%")).toBeInTheDocument();
    expect(screen.queryByText("Raw result")).not.toBeInTheDocument();
  });

  it("surfaces an anomaly next to the patient name with a caution note", async () => {
    installInputsFetch(riskInputs());
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [
        ...(riskRoute.outputs ?? []),
        { type: "anomaly", id: "anomaly", label: "Anomaly flag", required: true }
      ]
    };
    renderView(
      route,
      makeEntry(route, {
        prediction: makeEnvelope("risk-demo", [classificationBlock, shapBlock, anomalyBlock]),
        predictionStatus: "success"
      })
    );

    await screen.findByText("Resolved from the patient record");
    expect(screen.getByText("Anomaly detected")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(
      /classified as an outlier in the context of the training dataset/i
    );
    // The anomaly is rendered in the header, not as a duplicate output card.
    expect(screen.queryByText("Anomaly flag")).not.toBeInTheDocument();
  });

  it("shows a no-anomaly badge without the caution note", async () => {
    installInputsFetch(riskInputs());
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [
        ...(riskRoute.outputs ?? []),
        { type: "anomaly", id: "anomaly", label: "Anomaly flag", required: true }
      ]
    };
    renderView(
      route,
      makeEntry(route, {
        prediction: makeEnvelope("risk-demo", [
          classificationBlock,
          shapBlock,
          { ...anomalyBlock, value: false }
        ]),
        predictionStatus: "success"
      })
    );

    await screen.findByText("Resolved from the patient record");
    expect(screen.getByText("No anomaly")).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("uses the JSON fallback for an unknown output type", async () => {
    installInputsFetch(riskInputs());
    const route: PredictionRoute = {
      ...riskRoute,
      outputs: [{ type: "mystery", id: "mystery", label: "Mystery", required: true }]
    };
    renderView(
      route,
      makeEntry(route, {
        prediction: makeEnvelope("risk-demo", [
          { type: "mystery", id: "mystery", label: "Mystery", value: { hello: "world" } }
        ]),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByTestId("json-output")).toHaveTextContent("hello");
  });

  it("shows the empty-output state when a route returns no blocks", async () => {
    installInputsFetch(riskInputs());
    const route: PredictionRoute = { ...riskRoute, outputs: [] };
    renderView(
      route,
      makeEntry(route, {
        prediction: makeEnvelope("risk-demo", []),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("This route returned no outputs for these inputs.")).toBeInTheDocument();
  });

  it("places the explain action below the SHAP output and calls it", async () => {
    installInputsFetch(riskInputs());
    const onExplain = vi.fn();
    renderView(
      riskRoute,
      makeEntry(riskRoute, {
        prediction: makeEnvelope("risk-demo", [classificationBlock, shapBlock]),
        predictionStatus: "success"
      }),
      { onExplain }
    );

    await screen.findByText("Resolved from the patient record");
    const shapTitle = screen.getByText("Feature contributions");
    const explainButton = screen.getByRole("button", { name: "Explain" });
    expect(
      shapTitle.compareDocumentPosition(explainButton) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    fireEvent.click(explainButton);
    expect(onExplain).toHaveBeenCalledWith({ phq9: 12, adherence: 75, dose: 100 });
  });

  it("hides Explain when the route cannot explain", async () => {
    installInputsFetch(
      makeRouteInputs("survival-demo", maxPatient.id, { age: 40, group: 0 }, {
        sources: {
          age: { kind: "derived", from: "date_of_birth", transform: "age" },
          group: { kind: "patient_feature", id: "group" }
        }
      })
    );
    renderView(survivalRoute);

    await screen.findByText("Resolved from the patient record");
    expect(screen.queryByRole("button", { name: "Explain" })).not.toBeInTheDocument();
  });

  it("renders CIF outputs for a different route without assuming another layout", async () => {
    installInputsFetch(
      makeRouteInputs("survival-demo", maxPatient.id, { age: 40, group: 0 }, {
        sources: {
          age: { kind: "derived", from: "date_of_birth", transform: "age" },
          group: { kind: "patient_feature", id: "group" }
        }
      })
    );
    renderView(
      survivalRoute,
      makeEntry(survivalRoute, {
        prediction: makeEnvelope("survival-demo", [cifBlock]),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("Cumulative incidence — Control")).toBeInTheDocument();
    expect(screen.queryByText("68.0%")).not.toBeInTheDocument();
  });

  it("shows a retryable prediction error", async () => {
    installInputsFetch(riskInputs());
    const onCalculate = vi.fn();
    renderView(
      riskRoute,
      makeEntry(riskRoute, {
        predictionStatus: "error",
        error: "Backend API error (500): boom"
      }),
      { onCalculate }
    );

    await screen.findByText("Resolved from the patient record");
    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onCalculate).toHaveBeenCalledTimes(1);
  });

  it("refetches resolver inputs, invalidates stale results, and recalculates when the patient changes", async () => {
    installInputsFetch(riskInputs());
    const onInvalidateResult = vi.fn();
    const onCalculate = vi.fn();
    const { rerender } = renderView(riskRoute, makeEntry(riskRoute), {
      onInvalidateResult,
      onCalculate
    });
    await screen.findByText("Resolved from the patient record");

    const erika = makePatient({ id: "patient-erika", first_name: "Erika" });
    installInputsFetch(makeRouteInputs("risk-demo", erika.id, { phq9: 9, adherence: 90, dose: 50 }));

    rerender(
      <PredictionRouteView
        route={riskRoute}
        patient={erika}
        entry={makeEntry(riskRoute, { predictionStatus: "success" })}
        onEditPatient={vi.fn()}
        onCalculate={onCalculate}
        onExplain={vi.fn()}
        onInvalidateResult={onInvalidateResult}
      />
    );

    expect(await screen.findByText("9 points")).toBeInTheDocument();
    expect(onInvalidateResult).toHaveBeenCalledWith(erika.id, "risk-demo");

    // The app clears the old result; the view then recalculates automatically
    // with the new patient's resolved inputs.
    rerender(
      <PredictionRouteView
        route={riskRoute}
        patient={erika}
        entry={makeEntry(riskRoute)}
        onEditPatient={vi.fn()}
        onCalculate={onCalculate}
        onExplain={vi.fn()}
        onInvalidateResult={onInvalidateResult}
      />
    );
    await waitFor(() =>
      expect(onCalculate).toHaveBeenCalledWith({ phq9: 9, adherence: 90, dose: 50 })
    );
  });
});

function guidanceInputs(routeId: string, patientId = maxPatient.id) {
  const route =
    routeId === "guidance-demo"
      ? patientGuidanceRoute
      : { ...patientGuidanceRoute, id: routeId };
  return makeRouteInputs(
    route.id,
    patientId,
    Object.fromEntries(
      route.features.map((feature) => [feature.id, feature.default])
    )
  );
}

function guidanceEnvelope(
  route = patientGuidanceRoute,
  extraOutputs: Parameters<typeof makeEnvelope>[1] = []
) {
  const shapDescriptor = (route.outputs ?? []).find((output) => output.type === "shap");
  return makeEnvelope(route.id, [
    {
      type: "shap",
      id: shapDescriptor?.id ?? "shap",
      label: shapDescriptor?.label ?? "Contributions",
      value: [
        {
          feature_id: "alpha",
          feature_label: "Alpha",
          selected_value_label: "1",
          shap_value: 0.3
        },
        {
          feature_id: "beta",
          feature_label: "Beta",
          selected_value_label: "1",
          shap_value: -0.2
        }
      ]
    },
    ...extraOutputs
  ]);
}

describe("PredictionRouteView route view modes", () => {
  it("keeps medical-only routes on the medical presentation without a view switch", async () => {
    installInputsFetch(riskInputs());
    renderView(riskRoute);

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Patient" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Medical" })).not.toBeInTheDocument();
  });

  it("renders a patient-only route without medical controls, anomaly metadata, or raw SHAP", async () => {
    const route: PredictionRoute = {
      ...patientGuidanceRoute,
      views: ["patient"],
      outputs: [
        ...(patientGuidanceRoute.outputs ?? []),
        { type: "anomaly", id: "anomaly", label: "Anomaly flag", required: true }
      ]
    };
    installInputsFetch(guidanceInputs(route.id));
    renderView(
      route,
      makeEntry(route, {
        prediction: guidanceEnvelope(route, [
          { ...anomalyBlock, id: "anomaly", value: true }
        ]),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("This is the route's plain-language introduction.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Welcome, Max." })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Your Strengths" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Action Items" })).toBeInTheDocument();
    expect(screen.queryByText("Resolved from the patient record")).not.toBeInTheDocument();
    expect(screen.queryByText("Score contributions")).not.toBeInTheDocument();
    expect(screen.queryByText("Anomaly detected")).not.toBeInTheDocument();
    expect(screen.queryByText(/Anomaly/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Explain" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Patient" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Medical" })).not.toBeInTheDocument();
    expect(document.querySelectorAll("input, select, textarea")).toHaveLength(0);
  });

  it("switches between patient and medical presentations on one route page and updates the URL", async () => {
    installInputsFetch(guidanceInputs(patientGuidanceRoute.id));
    const onCalculate = vi.fn();
    renderView(
      patientGuidanceRoute,
      makeEntry(patientGuidanceRoute, {
        prediction: guidanceEnvelope(),
        predictionStatus: "success"
      }),
      { onCalculate }
    );

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Medical" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Patient" })).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(screen.getByRole("button", { name: "Patient" }));

    expect(screen.getByRole("heading", { name: "Welcome, Max." })).toBeInTheDocument();
    expect(screen.queryByText("Resolved from the patient record")).not.toBeInTheDocument();
    expect(window.location.search).toBe("?view=patient");
    expect(onCalculate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Medical" }));

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.queryByText("This is the route's plain-language introduction.")).not.toBeInTheDocument();
    expect(window.location.search).toBe("?view=medical");
    expect(onCalculate).not.toHaveBeenCalled();
  });

  it("selects the patient view from the ?view=patient deep link", async () => {
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/guidance-demo?view=patient`
    );
    installInputsFetch(guidanceInputs(patientGuidanceRoute.id));
    renderView(
      patientGuidanceRoute,
      makeEntry(patientGuidanceRoute, {
        prediction: guidanceEnvelope(),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByRole("heading", { name: "Welcome, Max." })).toBeInTheDocument();
    expect(screen.queryByText("Resolved from the patient record")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Patient" })).toHaveAttribute("aria-pressed", "true");
  });

  it("selects the medical view from ?view=medical", async () => {
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/guidance-demo?view=medical`
    );
    installInputsFetch(guidanceInputs(patientGuidanceRoute.id));
    renderView(
      patientGuidanceRoute,
      makeEntry(patientGuidanceRoute, {
        prediction: guidanceEnvelope(),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Welcome, Max." })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Medical" })).toHaveAttribute("aria-pressed", "true");
  });

  it("falls back to the first configured view for unknown or unavailable views", async () => {
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/guidance-demo?view=unknown`
    );
    installInputsFetch(guidanceInputs(patientGuidanceRoute.id));
    const { unmount } = renderView(
      patientGuidanceRoute,
      makeEntry(patientGuidanceRoute, {
        prediction: guidanceEnvelope(),
        predictionStatus: "success"
      })
    );

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    unmount();

    const patientFirstRoute: PredictionRoute = {
      ...patientGuidanceRoute,
      views: ["patient", "medical"]
    };
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/guidance-demo?view=unknown`
    );
    installInputsFetch(guidanceInputs(patientFirstRoute.id));
    const second = renderView(
      patientFirstRoute,
      makeEntry(patientFirstRoute, {
        prediction: guidanceEnvelope(patientFirstRoute),
        predictionStatus: "success"
      })
    );
    expect(
      await screen.findByRole("heading", { name: "Welcome, Max." })
    ).toBeInTheDocument();
    second.unmount();

    const medicalOnlyRoute: PredictionRoute = {
      ...patientGuidanceRoute,
      views: ["medical"]
    };
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/guidance-demo?view=patient`
    );
    installInputsFetch(guidanceInputs(medicalOnlyRoute.id));
    renderView(
      medicalOnlyRoute,
      makeEntry(medicalOnlyRoute, {
        prediction: guidanceEnvelope(medicalOnlyRoute),
        predictionStatus: "success"
      })
    );
    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Welcome, Max." })).not.toBeInTheDocument();
  });
});
