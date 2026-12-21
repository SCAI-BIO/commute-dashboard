"""Deterministic synthetic data for the COMMUTE NDD risk-difference demo.

This module is a demonstration data source only. It does not contain, derive
from, or represent real patient data, and the target is a synthetic
illustration, not a validated COMMUTE WP3 outcome.

Feature ranges
--------------
Demo covariates and their documented ranges:

- ``age``: 18-100 years.
- ``sex_at_birth``: 0 Male, 1 Female, 2 Other.
- ``covid_infection_severity``: 0 None, 1 Mild, 2 Moderate, 3 Severe/hospitalized.
  This and ``months_since_covid`` are internal synthetic-model columns, not
  patient-facing route inputs.
- ``months_since_covid``: 0-36 months; forced to 0 when severity is 0.
- ``diabetes``, ``hypertension``, ``cardiovascular_disease``,
  ``chronic_kidney_disease``, ``immunosuppression``: 0/1 flags.
- ``bmi``: 15-50 kg/m2.
- ``physical_activity_minutes_per_week``: 0-600 minutes.
- ``smoking_status``: 0 Never, 1 Former, 2 Current.
- ``alcohol_units_per_week``: 0-40 units.
- ``diet_quality``: 0 Poor, 1 Average, 2 Good.
- ``cognitive_activity``: 0 Low, 1 Moderate, 2 High.
- ``sleep_hours``: 3-12 hours.

Target model
------------
``ndd_risk`` is drawn from a logistic model with documented, plausible
directions. Age, COVID-19 severity, time since infection, cardiometabolic
comorbidities, BMI, smoking, and alcohol raise the synthetic risk; physical
activity, diet quality, and cognitive activity lower it. Sleep enters as a
deviation from seven hours, so both short and long sleep raise it. The
coefficients are demonstration placeholders and carry no clinical meaning.

The route never asks for the two exposure columns. Its counterfactual always
compares the fixed modeled exposure (severity 3, 12 months) with the zero/zero
not-exposed baseline, regardless of the patient's ``had_covid`` record flag.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


RANDOM_STATE = 42
TARGET_COLUMN = "ndd_risk"

COMMUTE_FEATURE_COLUMNS: tuple[str, ...] = (
    "age",
    "sex_at_birth",
    "covid_infection_severity",
    "months_since_covid",
    "diabetes",
    "hypertension",
    "cardiovascular_disease",
    "chronic_kidney_disease",
    "immunosuppression",
    "bmi",
    "physical_activity_minutes_per_week",
    "smoking_status",
    "alcohol_units_per_week",
    "diet_quality",
    "cognitive_activity",
    "sleep_hours",
)

# Deterministic synthetic associations, documented here so the demo target is
# auditable. All values are demo placeholders.
INTERCEPT = -1.35
AGE_PER_YEAR = 0.03
FEMALE_EFFECT = 0.05
COVID_SEVERITY_EFFECT = 0.55
MONTH_SINCE_COVID_EFFECT = 0.02
DIABETES_EFFECT = 0.45
HYPERTENSION_EFFECT = 0.25
CARDIOVASCULAR_EFFECT = 0.40
CHRONIC_KIDNEY_EFFECT = 0.50
IMMUNOSUPPRESSION_EFFECT = 0.35
BMI_PER_UNIT = 0.04
PHYSICAL_ACTIVITY_PER_MINUTE = -0.0025
SMOKING_PER_LEVEL = 0.25
ALCOHOL_PER_UNIT = 0.02
DIET_PER_LEVEL = -0.30
COGNITIVE_ACTIVITY_PER_LEVEL = -0.25
SLEEP_DEVIATION_FROM_SEVEN_HOURS = 0.15


def _require_positive_sample_count(n_samples: int) -> None:
    if isinstance(n_samples, bool) or not isinstance(n_samples, int):
        raise ValueError("n_samples must be an integer.")
    if n_samples < 10:
        raise ValueError("n_samples must be at least 10.")


def synthetic_logit(features: pd.DataFrame) -> np.ndarray:
    """Return the documented synthetic log-odds for a feature frame."""

    age = features["age"].to_numpy(dtype=float)
    sex_at_birth = features["sex_at_birth"].to_numpy(dtype=float)
    covid_severity = features["covid_infection_severity"].to_numpy(dtype=float)
    months_since_covid = features["months_since_covid"].to_numpy(dtype=float)
    bmi = features["bmi"].to_numpy(dtype=float)
    physical_activity = features["physical_activity_minutes_per_week"].to_numpy(dtype=float)
    smoking_status = features["smoking_status"].to_numpy(dtype=float)
    alcohol_units = features["alcohol_units_per_week"].to_numpy(dtype=float)
    diet_quality = features["diet_quality"].to_numpy(dtype=float)
    cognitive_activity = features["cognitive_activity"].to_numpy(dtype=float)
    sleep_hours = features["sleep_hours"].to_numpy(dtype=float)

    return (
        INTERCEPT
        + AGE_PER_YEAR * (age - 50.0)
        + FEMALE_EFFECT * (sex_at_birth == 1).astype(float)
        + COVID_SEVERITY_EFFECT * covid_severity
        + MONTH_SINCE_COVID_EFFECT * months_since_covid
        + DIABETES_EFFECT * features["diabetes"].to_numpy(dtype=float)
        + HYPERTENSION_EFFECT * features["hypertension"].to_numpy(dtype=float)
        + CARDIOVASCULAR_EFFECT * features["cardiovascular_disease"].to_numpy(dtype=float)
        + CHRONIC_KIDNEY_EFFECT * features["chronic_kidney_disease"].to_numpy(dtype=float)
        + IMMUNOSUPPRESSION_EFFECT * features["immunosuppression"].to_numpy(dtype=float)
        + BMI_PER_UNIT * (bmi - 25.0)
        + PHYSICAL_ACTIVITY_PER_MINUTE * physical_activity
        + SMOKING_PER_LEVEL * smoking_status
        + ALCOHOL_PER_UNIT * alcohol_units
        + DIET_PER_LEVEL * (diet_quality - 1.0)
        + COGNITIVE_ACTIVITY_PER_LEVEL * (cognitive_activity - 1.0)
        + SLEEP_DEVIATION_FROM_SEVEN_HOURS * np.abs(sleep_hours - 7.0)
    )


def generate_commute_ndd_dataset(
    n_samples: int = 1000,
    random_state: int = RANDOM_STATE,
) -> tuple[pd.DataFrame, pd.Series]:
    """Generate a reproducible synthetic COMMUTE feature frame and target.

    Re-running with the same arguments returns identical values. The target is
    a binary synthetic ``ndd_risk`` indicator drawn from :func:`synthetic_logit`.
    """

    _require_positive_sample_count(n_samples)
    rng = np.random.default_rng(random_state)

    age = rng.integers(18, 101, size=n_samples)
    sex_at_birth = rng.choice([0, 1, 2], p=[0.49, 0.49, 0.02], size=n_samples)
    covid_infection_severity = rng.choice([0, 1, 2, 3], p=[0.45, 0.30, 0.18, 0.07], size=n_samples)
    months_since_covid = np.where(
        covid_infection_severity == 0,
        0,
        rng.integers(0, 37, size=n_samples),
    )

    diabetes = rng.binomial(1, 0.12, size=n_samples)
    hypertension = rng.binomial(1, 0.30, size=n_samples)
    cardiovascular_disease = rng.binomial(1, 0.09, size=n_samples)
    chronic_kidney_disease = rng.binomial(1, 0.07, size=n_samples)
    immunosuppression = rng.binomial(1, 0.05, size=n_samples)

    bmi = np.clip(np.round(rng.normal(27.0, 5.5, size=n_samples), 1), 15.0, 50.0)
    physical_activity_minutes_per_week = np.clip(
        np.round(rng.normal(150.0, 90.0, size=n_samples)),
        0,
        600,
    ).astype(int)
    smoking_status = rng.choice([0, 1, 2], p=[0.55, 0.25, 0.20], size=n_samples)
    alcohol_units_per_week = np.clip(
        np.round(rng.normal(6.0, 7.0, size=n_samples)),
        0,
        40,
    ).astype(int)
    diet_quality = rng.choice([0, 1, 2], p=[0.30, 0.45, 0.25], size=n_samples)
    cognitive_activity = rng.choice([0, 1, 2], p=[0.30, 0.45, 0.25], size=n_samples)
    sleep_hours = np.clip(np.round(rng.normal(7.0, 1.3, size=n_samples), 1), 3.0, 12.0)

    features = pd.DataFrame(
        {
            "age": age,
            "sex_at_birth": sex_at_birth,
            "covid_infection_severity": covid_infection_severity,
            "months_since_covid": months_since_covid,
            "diabetes": diabetes,
            "hypertension": hypertension,
            "cardiovascular_disease": cardiovascular_disease,
            "chronic_kidney_disease": chronic_kidney_disease,
            "immunosuppression": immunosuppression,
            "bmi": bmi,
            "physical_activity_minutes_per_week": physical_activity_minutes_per_week,
            "smoking_status": smoking_status,
            "alcohol_units_per_week": alcohol_units_per_week,
            "diet_quality": diet_quality,
            "cognitive_activity": cognitive_activity,
            "sleep_hours": sleep_hours,
        },
        columns=list(COMMUTE_FEATURE_COLUMNS),
    )

    probability = 1.0 / (1.0 + np.exp(-synthetic_logit(features)))
    target = rng.binomial(1, probability, size=n_samples)
    return features, pd.Series(target, name=TARGET_COLUMN)
