import type {
  FeatureSchema,
  OutputBlock,
  PatientRecord,
  PatientRouteInputs,
  PredictionEnvelope,
  PredictionRoute,
  PredictionRoutesResponse
} from "../api";
import type { RouteEntry } from "../types";

/**
 * Shared route/envelope fixtures. Shapes mirror the discovery and standardized
 * envelope contracts delivered by the backend prediction-route work.
 */

export const riskRoute: PredictionRoute = {
  id: "risk-demo",
  label: "Risk demo",
  description: "A classification route with numeric and categorical inputs.",
  features: [
    {
      id: "phq9",
      label: "PHQ-9",
      dtype: "numeric",
      default: 12,
      category: "clinical",
      min: 0,
      max: 27,
      step: 1,
      widget: "slider",
      unit: "points",
      help: "Depression symptom score."
    },
    {
      id: "adherence",
      label: "Adherence",
      dtype: "categorical",
      default: 75,
      category: "adherence",
      options: [
        { value: 50, label: "Low" },
        { value: 75, label: "Moderate" },
        { value: 90, label: "High" }
      ],
      widget: "select"
    },
    {
      id: "dose",
      label: "Dose",
      dtype: "numeric",
      default: 100,
      category: "medications",
      min: 0,
      max: 200,
      step: 5,
      widget: "number",
      unit: "mg/day"
    }
  ],
  outputs: [
    { type: "classification", id: "prediction", label: "Prediction", required: true },
    { type: "shap", id: "shap_values", label: "Feature contributions", required: true },
    { type: "text_explanation", id: "explanation", label: "Explanation", required: false }
  ],
  endpoints: {
    predict: "/api/prediction-routes/risk-demo/predict",
    explain: "/api/prediction-routes/risk-demo/explain"
  },
  default: true
};

export const survivalRoute: PredictionRoute = {
  id: "survival-demo",
  label: "Survival demo",
  description: "A time-to-event route with curves and a treatment effect.",
  features: [
    {
      id: "age",
      label: "Age",
      dtype: "numeric",
      default: 40,
      category: "demographics",
      min: 18,
      max: 90,
      step: 1,
      widget: "number",
      unit: "years"
    },
    {
      id: "group",
      label: "Group",
      dtype: "categorical",
      default: 0,
      category: "demographics",
      options: [
        { value: 0, label: "Control" },
        { value: 1, label: "Treatment" }
      ]
    }
  ],
  outputs: [
    { type: "cif_curve", id: "cif", label: "Cumulative incidence", required: true },
    {
      type: "counterfactual_cif_curve",
      id: "counterfactual_cif",
      label: "Counterfactual incidence",
      required: true
    },
    { type: "ite", id: "ite", label: "Treatment effect", required: false },
    { type: "table", id: "table", label: "Summary table", required: false }
  ],
  endpoints: {
    predict: "/api/prediction-routes/survival-demo/predict"
  }
};

export const patientGuidanceFeatures: FeatureSchema[] = [
  {
    id: "alpha",
    label: "Alpha",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Alpha is associated with a lower demo score.",
      positive_contribution: "Alpha is associated with a higher demo score."
    }
  },
  {
    id: "beta",
    label: "Beta",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Beta is associated with a lower demo score.",
      positive_contribution: "Beta is associated with a higher demo score."
    }
  },
  {
    id: "gamma",
    label: "Gamma",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Gamma is associated with a lower demo score.",
      positive_contribution: "Gamma is associated with a higher demo score."
    }
  },
  {
    id: "delta",
    label: "Delta",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Delta is associated with a lower demo score."
    }
  },
  {
    id: "epsilon",
    label: "Epsilon",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      positive_contribution: "Epsilon is associated with a higher demo score."
    }
  },
  {
    id: "zeta",
    label: "Zeta",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10
  },
  {
    id: "eta",
    label: "Eta",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Eta is associated with a lower demo score.",
      positive_contribution: "Eta is associated with a higher demo score."
    }
  },
  {
    id: "theta",
    label: "Theta",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Theta is associated with a lower demo score.",
      positive_contribution: "Theta is associated with a higher demo score."
    }
  },
  {
    id: "iota",
    label: "Iota",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Iota is associated with a lower demo score.",
      positive_contribution: "Iota is associated with a higher demo score."
    }
  },
  {
    id: "kappa",
    label: "Kappa",
    dtype: "numeric",
    default: 1,
    min: 0,
    max: 10,
    patient_guidance: {
      negative_contribution: "Kappa is associated with a lower demo score.",
      positive_contribution: "Kappa is associated with a higher demo score."
    }
  }
];

/** A generic patient-facing route based on a score, with no classification output. */
export const patientGuidanceRoute: PredictionRoute = {
  id: "guidance-demo",
  label: "Guidance demo",
  description: "A generic route with optional per-feature patient guidance.",
  views: ["medical", "patient"],
  patient_view: {
    introduction: "This is the route's plain-language introduction.",
    result_explanation: "This route reports a demonstration score for your profile."
  },
  features: patientGuidanceFeatures,
  outputs: [
    {
      type: "shap",
      id: "score_shap",
      label: "Score contributions",
      required: true
    },
    { type: "score", id: "score", label: "Score", required: true }
  ],
  endpoints: {
    predict: "/api/prediction-routes/guidance-demo/predict"
  }
};

/** A non-risk-difference fixture: SHAP explains a predicted factual risk. */
export const factualRiskRoute: PredictionRoute = {
  id: "factual-risk-demo",
  label: "Factual risk demo",
  description: "A generic route whose SHAP output explains a predicted factual risk.",
  views: ["medical", "patient"],
  patient_view: {
    introduction: "This introduction describes a predicted factual risk assessment.",
    result_explanation:
      "This route reports a predicted factual risk from the same fitted model."
  },
  features: patientGuidanceFeatures,
  outputs: [
    {
      type: "classification",
      id: "factual_risk",
      label: "Predicted factual risk",
      required: true
    },
    {
      type: "shap",
      id: "factual_shap",
      label: "Factual-risk feature contributions",
      required: true
    }
  ],
  endpoints: {
    predict: "/api/prediction-routes/factual-risk-demo/predict"
  }
};

export const predictionRoutesResponse: PredictionRoutesResponse = {
  schema_version: "1",
  default_route_id: "risk-demo",
  routes: [riskRoute, survivalRoute]
};

export const classificationBlock: OutputBlock = {
  type: "classification",
  id: "prediction",
  label: "Prediction",
  value: {
    label: "Resistant",
    score: 0.68,
    conformal_prediction: {
      confidence_level: 95,
      label: "Resistant",
      included_classes: ["Resistant"]
    }
  }
};

export const riskDifferenceBlock: OutputBlock = {
  type: "classification",
  id: "risk_difference",
  label: "Estimated NDD risk difference",
  value: {
    label: "Increased risk",
    score: 0.12,
    risk_with_covid: 0.32,
    risk_without_covid: 0.2,
    risk_difference: 0.12,
    direction: "increased"
  }
};

export const shapBlock: OutputBlock = {
  type: "shap",
  id: "shap_values",
  label: "Feature contributions",
  value: [
    { feature_id: "phq9", feature_label: "PHQ-9", shap_value: 0.3 },
    { feature_id: "dose", feature_label: "Dose", shap_value: -0.2 }
  ]
};

export const commuteShapBlock: OutputBlock = {
  type: "shap",
  id: "shap",
  label: "Risk-difference feature contributions",
  value: [
    {
      feature_id: "bmi",
      feature_label: "Body mass index",
      selected_value: 27.5,
      selected_value_label: "27.5 kg/m2",
      shap_with_covid: 0.23,
      shap_without_covid: 0.05,
      shap_value: 0.18,
      abs_shap_value: 0.18,
      direction: "raises"
    },
    {
      feature_id: "physical_activity_minutes_per_week",
      feature_label: "Physical activity",
      selected_value: 150,
      selected_value_label: "150 minutes/week",
      shap_with_covid: 0.04,
      shap_without_covid: 0.11,
      shap_value: -0.07,
      abs_shap_value: 0.07,
      direction: "lowers"
    }
  ],
  metadata: {
    basis: "risk_difference_contrast",
    basis_description:
      "SHAP contribution to the estimated NDD risk difference for each clinical feature: modeled-exposure SHAP minus not-exposed counterfactual SHAP.",
    basis_note:
      "These clinical entries explain contributions to the estimated NDD risk difference, not baseline risk alone.",
    sum_note:
      "The omitted fixed exposure features account for the remainder of the risk difference. The classification block is the authoritative total.",
    chart_note:
      "Bars show each clinical feature's contribution to the estimated NDD risk difference; the omitted fixed exposure features account for the remainder."
  }
};

export const explanationBlock: OutputBlock = {
  type: "text_explanation",
  id: "explanation",
  label: "Explanation",
  value: "**Key drivers**\n\n- PHQ-9 is elevated."
};

export const regressionBlock: OutputBlock = {
  type: "regression",
  id: "outcome",
  label: "Predicted outcome",
  value: { value: 3.5, unit: "points", interval: [2.8, 4.2] }
};

export const scoreBlock: OutputBlock = {
  type: "score",
  id: "severity",
  label: "Severity score",
  value: { score: 7, unit: "points", range: [0, 10] }
};

export const embeddingBlock: OutputBlock = {
  type: "embedding",
  id: "embedding",
  label: "Embedding",
  value: {
    points: [
      { x: 0, y: 0, class_value: 0 },
      { x: 1, y: 2, class_value: 1 }
    ]
  }
};

export const anomalyBlock: OutputBlock = {
  type: "anomaly",
  id: "anomaly",
  label: "Anomaly",
  value: true
};

export const tableBlock: OutputBlock = {
  type: "table",
  id: "table",
  label: "Summary table",
  value: {
    columns: ["Group", "Count"],
    rows: [
      ["Control", 10],
      ["Treatment", 12]
    ]
  }
};

export const cifBlock: OutputBlock = {
  type: "cif_curve",
  id: "cif",
  label: "Cumulative incidence",
  metadata: { scenario: "Control" },
  value: {
    time: [0, 6, 12],
    values: [0, 0.2, 0.4],
    lower: [0, 0.1, 0.25],
    upper: [0, 0.3, 0.55],
    unit: "probability"
  }
};

export const counterfactualCifBlock: OutputBlock = {
  type: "counterfactual_cif_curve",
  id: "counterfactual_cif",
  label: "Counterfactual incidence",
  metadata: { scenario: "Treatment" },
  value: {
    time: [0, 6, 12],
    values: [0, 0.1, 0.2],
    lower: [0, 0.05, 0.1],
    upper: [0, 0.15, 0.3]
  }
};

export const iteScalarBlock: OutputBlock = {
  type: "ite",
  id: "ite",
  label: "Treatment effect",
  metadata: { contrast: "Treatment vs control" },
  value: { estimate: -0.12, lower: -0.2, upper: -0.04, unit: "probability" }
};

export const iteCurveBlock: OutputBlock = {
  type: "ite",
  id: "ite",
  label: "Treatment effect",
  metadata: { contrast: "Treatment vs control" },
  value: {
    estimate: -0.12,
    time: [0, 6, 12],
    difference: [0, -0.1, -0.2],
    lower: [0, -0.15, -0.3],
    upper: [0, -0.05, -0.1],
    unit: "probability"
  }
};

export const jsonBlock: OutputBlock = {
  type: "json",
  id: "raw",
  label: "Raw result",
  value: { anything: [1, 2, 3] }
};

export function makeEnvelope(
  routeId: string,
  outputs: OutputBlock[],
  overrides: Partial<PredictionEnvelope> = {}
): PredictionEnvelope {
  return {
    schema_version: "1",
    route_id: routeId,
    features: {},
    outputs,
    model: {},
    disclaimer: "Synthetic data for demonstration only.",
    warnings: [],
    ...overrides
  };
}

export function makeEntry(
  _route?: PredictionRoute,
  overrides: Partial<RouteEntry> = {}
): RouteEntry {
  return {
    prediction: null,
    explanation: null,
    predictionStatus: "idle",
    explainStatus: "idle",
    error: null,
    explanationError: null,
    ...overrides
  };
}

export const maxPatient: PatientRecord = {
  id: "patient-max",
  clinician_id: "clinician-demo",
  first_name: "Max",
  last_name: "Mustermann",
  clinical_data: {
    date_of_birth: "1985-12-10",
    had_covid: true,
    first_covid_date: "2022-03-14",
    clinical_features: {
      sex_at_birth: 1,
      phq9: 18,
      bmi: 27.5
    },
    genetics: {},
    proteomics: {}
  },
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-02T10:00:00Z"
};

export const erikaPatient: PatientRecord = {
  ...maxPatient,
  id: "patient-erika",
  first_name: "Erika",
  last_name: "Mustermann",
  clinical_data: {
    ...maxPatient.clinical_data,
    date_of_birth: "1990-04-02",
    had_covid: false,
    first_covid_date: null,
    clinical_features: { sex_at_birth: 0, phq9: 9 }
  },
  updated_at: "2026-01-03T10:00:00Z"
};

export function makePatient(overrides: Partial<PatientRecord> = {}): PatientRecord {
  return {
    ...maxPatient,
    ...overrides,
    clinical_data: {
      ...maxPatient.clinical_data,
      ...(overrides.clinical_data ?? {})
    }
  };
}

export function makeRouteInputs(
  routeId: string,
  patientId: string,
  values: Record<string, unknown>,
  overrides: Partial<PatientRouteInputs> = {}
): PatientRouteInputs {
  return {
    route_id: routeId,
    patient_id: patientId,
    values,
    missing: [],
    sources: Object.fromEntries(
      Object.keys(values).map((featureId) => [
        featureId,
        { kind: "patient_feature", id: featureId }
      ])
    ),
    ...overrides
  };
}

/** Resolver inputs for the shared risk route fixture. */
export function riskInputs(patientId = maxPatient.id): PatientRouteInputs {
  return makeRouteInputs("risk-demo", patientId, {
    phq9: 12,
    adherence: 75,
    dose: 100
  });
}
