"""Deterministic synthetic data for the COMMUTE NDD risk demo.

This module is a demonstration data source only. It does not contain, derive
from, or represent real patient data, and the target is a synthetic
illustration, not a validated COMMUTE WP3 outcome.

Feature ranges
--------------
Demo covariates and their documented ranges:

- ``age``: 18-100 years.
- ``sex_at_birth``: 0 Female, 1 Male.
- ``family_history``, ``diabetes``, ``hypertension``, ``obesity``,
  ``high_cholesterol``, ``head_injury``, ``depression``, ``hearing_impairment``,
  ``hearing_aid``, ``smoking``, ``alcohol``, ``living_alone``,
  ``social_interaction``, ``loneliness``, ``vision_loss``: 0/1 flags.
- ``physical_activity``: 0 "Not active at all", 1 "Not very active",
  2 "Pretty active", 3 "Very active".
- ``education``: 1 "<= 6 years", 2 "7-12 years", 3 "> 12 years".

Target model
------------
``ndd_risk`` is drawn from a logistic model with documented, plausible
directions. Age, family history, cardiometabolic comorbidities, head injury,
depression, smoking, alcohol, living alone, hearing and vision problems, and
loneliness raise the synthetic risk; female sex, social interaction, physical
activity, hearing-aid use, and higher education lower it. The coefficients are
demonstration placeholders and carry no clinical meaning.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


RANDOM_STATE = 42
TARGET_COLUMN = "ndd_risk"

COMMUTE_FEATURE_COLUMNS: tuple[str, ...] = (
    "age",
    "sex_at_birth",
    "family_history",
    "hypertension",
    "obesity",
    "high_cholesterol",
    "diabetes",
    "head_injury",
    "depression",
    "hearing_impairment",
    "hearing_aid",
    "smoking",
    "alcohol",
    "living_alone",
    "social_interaction",
    "physical_activity",
    "loneliness",
    "vision_loss",
    "education",
)

# Deterministic synthetic associations, documented here so the demo target is
# auditable. All values are demo placeholders.
INTERCEPT = -1.35
AGE_PER_YEAR = 0.03
FEMALE_EFFECT = 0.05
FAMILY_HISTORY_EFFECT = 0.20
HYPERTENSION_EFFECT = 0.25
OBESITY_EFFECT = 0.30
HIGH_CHOLESTEROL_EFFECT = 0.35
DIABETES_EFFECT = 0.45
HEAD_INJURY_EFFECT = 0.20
DEPRESSION_EFFECT = 0.25
SMOKING_EFFECT = 0.15
ALCOHOL_EFFECT = 0.10
LIVING_ALONE_EFFECT = 0.05
SOCIAL_INTERACTION_EFFECT = -0.05
PHYSICAL_ACTIVITY_EFFECT_PER_LEVEL = -0.10
HEARING_IMPAIRMENT_EFFECT = 0.10
HEARING_AID_EFFECT = -0.05
LONELINESS_EFFECT = 0.10
VISION_LOSS_EFFECT = 0.15
EDUCATION_EFFECT_PER_LEVEL = -0.10


def _require_positive_sample_count(n_samples: int) -> None:
    if isinstance(n_samples, bool) or not isinstance(n_samples, int):
        raise ValueError("n_samples must be an integer.")
    if n_samples < 10:
        raise ValueError("n_samples must be at least 10.")


def synthetic_logit(features: pd.DataFrame) -> np.ndarray:
    """Return the documented synthetic log-odds for a feature frame."""

    age = features["age"].to_numpy(dtype=float)
    sex_at_birth = features["sex_at_birth"].to_numpy(dtype=float)
    family_history = features["family_history"].to_numpy(dtype=float)
    hypertension = features["hypertension"].to_numpy(dtype=float)
    obesity = features["obesity"].to_numpy(dtype=float)
    high_cholesterol = features["high_cholesterol"].to_numpy(dtype=float)
    diabetes = features["diabetes"].to_numpy(dtype=float)
    head_injury = features["head_injury"].to_numpy(dtype=float)
    depression = features["depression"].to_numpy(dtype=float)
    smoking = features["smoking"].to_numpy(dtype=float)
    alcohol = features["alcohol"].to_numpy(dtype=float)
    living_alone = features["living_alone"].to_numpy(dtype=float)
    social_interaction = features["social_interaction"].to_numpy(dtype=float)
    physical_activity = features["physical_activity"].to_numpy(dtype=float)
    hearing_impairment = features["hearing_impairment"].to_numpy(dtype=float)
    hearing_aid = features["hearing_aid"].to_numpy(dtype=float)
    loneliness = features["loneliness"].to_numpy(dtype=float)
    vision_loss = features["vision_loss"].to_numpy(dtype=float)
    education = features["education"].to_numpy(dtype=float)

    return (
        INTERCEPT
        + AGE_PER_YEAR * (age - 50.0)
        + FEMALE_EFFECT * (sex_at_birth == 0).astype(float)
        + FAMILY_HISTORY_EFFECT * family_history
        + HYPERTENSION_EFFECT * hypertension
        + OBESITY_EFFECT * obesity
        + HIGH_CHOLESTEROL_EFFECT * high_cholesterol
        + DIABETES_EFFECT * diabetes
        + HEAD_INJURY_EFFECT * head_injury
        + DEPRESSION_EFFECT * depression
        + SMOKING_EFFECT * smoking
        + ALCOHOL_EFFECT * alcohol
        + LIVING_ALONE_EFFECT * living_alone
        + SOCIAL_INTERACTION_EFFECT * social_interaction
        + PHYSICAL_ACTIVITY_EFFECT_PER_LEVEL * physical_activity
        + HEARING_IMPAIRMENT_EFFECT * hearing_impairment
        + HEARING_AID_EFFECT * hearing_aid
        + LONELINESS_EFFECT * loneliness
        + VISION_LOSS_EFFECT * vision_loss
        + EDUCATION_EFFECT_PER_LEVEL * education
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
    sex_at_birth = rng.choice([0, 1], p=[0.5, 0.5], size=n_samples)
    family_history = rng.binomial(1, 0.20, size=n_samples)

    diabetes = rng.binomial(1, 0.12, size=n_samples)
    hypertension = rng.binomial(1, 0.30, size=n_samples)
    obesity = rng.binomial(1, 0.25, size=n_samples)
    high_cholesterol = rng.binomial(1, 0.20, size=n_samples)
    head_injury = rng.binomial(1, 0.10, size=n_samples)
    depression = rng.binomial(1, 0.15, size=n_samples)
    smoking = rng.binomial(1, 0.20, size=n_samples)
    alcohol = rng.binomial(1, 0.10, size=n_samples)
    living_alone = rng.binomial(1, 0.30, size=n_samples)
    social_interaction = rng.binomial(1, 0.40, size=n_samples)
    physical_activity = rng.choice([0, 1, 2, 3], p=[0.25, 0.35, 0.25, 0.15], size=n_samples)
    hearing_impairment = rng.binomial(1, 0.10, size=n_samples)
    hearing_aid = rng.binomial(1, 0.05, size=n_samples)
    loneliness = rng.binomial(1, 0.20, size=n_samples)
    vision_loss = rng.binomial(1, 0.10, size=n_samples)
    education = rng.choice([1, 2, 3], p=[0.30, 0.50, 0.20], size=n_samples)

    features = pd.DataFrame(
        {
            "age": age,
            "sex_at_birth": sex_at_birth,
            "family_history": family_history,
            "diabetes": diabetes,
            "hypertension": hypertension,
            "obesity": obesity,
            "high_cholesterol": high_cholesterol,
            "head_injury": head_injury,
            "depression": depression,
            "smoking": smoking,
            "alcohol": alcohol,
            "living_alone": living_alone,
            "social_interaction": social_interaction,
            "physical_activity": physical_activity,
            "hearing_impairment": hearing_impairment,
            "hearing_aid": hearing_aid,
            "loneliness": loneliness,
            "vision_loss": vision_loss,
            "education": education
        },
        columns=list(COMMUTE_FEATURE_COLUMNS),
    )

    probability = 1.0 / (1.0 + np.exp(-synthetic_logit(features)))
    target = rng.binomial(1, probability, size=n_samples)
    return features, pd.Series(target, name=TARGET_COLUMN)
