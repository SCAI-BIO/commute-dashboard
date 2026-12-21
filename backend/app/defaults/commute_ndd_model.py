"""In-process synthetic NDD risk-difference model for the COMMUTE demo.

The adapter owns one classifier, one SHAP explainer, and one anomaly detector.
It is a demonstration placeholder: it is not a validated COMMUTE WP3 model and
the risk difference is a model-based comparison, not a causal estimate.

The model is fitted lazily once per parameter set, cached for the process
lifetime, and protected by a lock. ``reset_commute_ndd_model()`` clears the
cache for tests and for operators who want to observe a fresh fit.

The public route accepts only the 14 non-exposure features. The two COVID-19
exposure columns stay in the synthetic model so every patient can receive a
documented fixed modeled-exposure versus not-exposed comparison.
"""

from __future__ import annotations

from threading import Lock
from typing import Any, Mapping

import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from .commute_ndd_data import (
    COMMUTE_FEATURE_COLUMNS,
    RANDOM_STATE,
    generate_commute_ndd_dataset,
)


COVID_FEATURE_IDS = ("covid_infection_severity", "months_since_covid")
# The route no longer accepts patient-reported exposure values. The demo uses a
# documented fixed exposure for the "with COVID-19" side of the counterfactual;
# the baseline side remains zero/zero.
MODELED_COVID_EXPOSURE = {
    "covid_infection_severity": 3,
    "months_since_covid": 12,
}
MODELED_COVID_EXPOSURE_DESCRIPTION = (
    "Fixed demonstration assumption: severe/hospitalized COVID-19 infection "
    "12 months ago. It is not a patient-reported severity."
)
COVID_COUNTERFACTUAL_VALUES = {
    "covid_infection_severity": 0,
    "months_since_covid": 0,
}

DEFAULT_N_SAMPLES = 800
DEFAULT_N_ESTIMATORS = 100
DEFAULT_CONTAMINATION = 0.05
SHAP_BACKGROUND_ROWS = 60
SHAP_SUM_TOLERANCE = 1e-4


class CommuteNddModel:
    """Synthetic NDD-risk classifier with SHAP and anomaly helpers."""

    shap_sum_tolerance = SHAP_SUM_TOLERANCE

    def __init__(
        self,
        *,
        n_samples: int = DEFAULT_N_SAMPLES,
        n_estimators: int = DEFAULT_N_ESTIMATORS,
        random_state: int = RANDOM_STATE,
        contamination: float = DEFAULT_CONTAMINATION,
    ) -> None:
        if isinstance(n_estimators, bool) or not isinstance(n_estimators, int) or n_estimators < 10:
            raise ValueError("n_estimators must be an integer of at least 10.")
        if not isinstance(contamination, (int, float)) or isinstance(contamination, bool):
            raise ValueError("contamination must be numeric.")
        if not 0.0 < float(contamination) < 0.5:
            raise ValueError("contamination must be between 0 and 0.5.")

        self.random_state = random_state
        self.n_estimators = n_estimators
        self.contamination = float(contamination)
        self.feature_cols = list(COMMUTE_FEATURE_COLUMNS)

        features, target = generate_commute_ndd_dataset(
            n_samples=n_samples,
            random_state=random_state,
        )
        self.X = features
        self.y = target

        self._prepare_data()
        self._train_model()
        self._setup_anomaly_detector()
        self._setup_shap_explainer()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _prepare_data(self) -> None:
        self.X_train, self.X_test, self.y_train, self.y_test = train_test_split(
            self.X,
            self.y,
            test_size=0.25,
            random_state=self.random_state,
            stratify=self.y,
        )

    def _train_model(self) -> None:
        self.classifier = RandomForestClassifier(
            n_estimators=self.n_estimators,
            max_depth=None,
            min_samples_leaf=2,
            random_state=self.random_state,
            n_jobs=-1,
        )
        self.classifier.fit(self.X_train, self.y_train)
        self.auc = float(
            roc_auc_score(
                self.y_test,
                self.classifier.predict_proba(self.X_test)[:, 1],
            )
        )

    def _setup_anomaly_detector(self) -> None:
        # Fit on the held-out synthetic test split, as specified for the demo.
        self.isolation_forest = IsolationForest(
            n_estimators=min(self.n_estimators, 100),
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=-1,
        )
        self.isolation_forest.fit(self.X_test)

    def _setup_shap_explainer(self) -> None:
        background = self.X_train.sample(
            n=min(SHAP_BACKGROUND_ROWS, len(self.X_train)),
            random_state=self.random_state,
        )
        self.shap_explainer = shap.TreeExplainer(
            self.classifier,
            data=background,
            model_output="probability",
            feature_perturbation="interventional",
        )

    # ------------------------------------------------------------------
    # Predictions
    # ------------------------------------------------------------------
    def _as_frame(self, features: Any) -> pd.DataFrame:
        if isinstance(features, pd.DataFrame):
            frame = features.copy()
        elif isinstance(features, pd.Series):
            frame = features.to_frame().T
        elif isinstance(features, Mapping):
            frame = pd.DataFrame([dict(features)])
        else:
            raise TypeError("features must be a mapping, pandas Series, or DataFrame.")

        missing = [feature_id for feature_id in self.feature_cols if feature_id not in frame.columns]
        if missing:
            raise ValueError(f"Missing required features: {', '.join(missing)}.")
        return frame.loc[:, self.feature_cols]

    def predict_proba(self, features: Any) -> float:
        """Return the synthetic NDD risk for one profile."""

        frame = self._as_frame(features)
        return float(self.classifier.predict_proba(frame)[0, 1])

    def modeled_covid_profile(self, features: Any) -> dict[str, Any]:
        """Return a full model profile using the fixed modeled exposure.

        Route inputs intentionally omit the two COVID-19 exposure columns. The
        demo still evaluates the same fitted model with a documented fixed
        exposure so every patient gets a counterfactual comparison.
        """

        profile = (
            dict(features)
            if isinstance(features, Mapping)
            else self._as_frame(features).iloc[0].to_dict()
        )
        profile.update(MODELED_COVID_EXPOSURE)
        return self._as_frame(profile).iloc[0].to_dict()

    def counterfactual_features(self, features: Any) -> dict[str, Any]:
        """Return the profile with both COVID-19 features set to their baseline."""

        frame = self._as_frame(features)
        counterfactual = frame.iloc[0].to_dict()
        counterfactual.update(COVID_COUNTERFACTUAL_VALUES)
        return counterfactual

    def predict_counterfactual(self, features: Any) -> float:
        """Return the same model's risk at the not-exposed baseline."""

        return self.predict_proba(self.counterfactual_features(features))

    def risk_difference(self, features: Any) -> dict[str, float]:
        """Return the modeled-exposure, baseline, and difference risks."""

        risk_with_covid = self.predict_proba(features)
        risk_without_covid = self.predict_counterfactual(features)
        return {
            "risk_with_covid": risk_with_covid,
            "risk_without_covid": risk_without_covid,
            "risk_difference": risk_with_covid - risk_without_covid,
        }

    def get_shap_values(self, features: Any) -> np.ndarray:
        """Return per-feature SHAP contributions for one profile."""

        frame = self._as_frame(features)
        raw_values = self.shap_explainer.shap_values(frame)
        return self._extract_shap_row(raw_values, len(frame))

    def _extract_shap_row(self, raw_values: Any, n_rows: int) -> np.ndarray:
        # Mirrors the robust legacy shape handling without modifying the legacy
        # model; shap versions return list, 2-D, or 3-D arrays here.
        values = raw_values[-1] if isinstance(raw_values, list) else raw_values
        array = np.asarray(values, dtype=float)
        n_features = len(self.feature_cols)

        if array.ndim == 3:
            if array.shape[0] == n_rows and array.shape[1] == n_features:
                array = array[:, :, -1]
            elif array.shape[1] == n_rows and array.shape[2] == n_features:
                array = array[:, :, -1].T
            elif n_rows == 1:
                array = array[0, :, -1]
        if array.ndim == 2:
            if array.shape == (n_rows, n_features):
                array = array[0] if n_rows == 1 else array
            elif array.shape == (n_features, n_rows):
                array = array.T[0]
            elif array.shape[0] == n_features and array.shape[1] >= 2:
                array = array[:, -1]
            elif n_rows == 1 and array.shape[1] == n_features:
                array = array[0]
        if array.ndim > 1:
            array = array.reshape(-1)[:n_features]
        if len(array) != n_features:
            raise ValueError(
                f"SHAP returned {len(array)} values for {n_features} features."
            )
        return np.asarray(array, dtype=float)

    def is_anomaly(self, features: Any) -> bool:
        """Return whether the profile is flagged as anomalous (yes/no)."""

        frame = self._as_frame(features)
        return bool(self.isolation_forest.predict(frame)[0] == -1)

    def anomaly_score(self, features: Any) -> float:
        """Return the raw IsolationForest decision score (lower is stranger)."""

        frame = self._as_frame(features)
        return float(self.isolation_forest.decision_function(frame)[0])

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------
    def metadata(self) -> dict[str, Any]:
        return {
            "type": "RandomForestClassifier",
            "synthetic": True,
            "demo": True,
            "validated": False,
            "auc": round(float(self.auc), 6),
            "feature_order": list(self.feature_cols),
            "training_rows": len(self.X_train),
            "test_rows": len(self.X_test),
            "anomaly_detector": "IsolationForest",
            "anomaly_contamination": self.contamination,
            "shap_sum_tolerance": self.shap_sum_tolerance,
            "modeled_covid_exposure": {
                "description": MODELED_COVID_EXPOSURE_DESCRIPTION,
                "values": dict(MODELED_COVID_EXPOSURE),
            },
            "counterfactual": {
                "description": (
                    "Same fitted model with the fixed modeled COVID-19 exposure "
                    "(covid_infection_severity=3, months_since_covid=12) versus "
                    "the same profile with both exposure columns set to 0. The "
                    "exposure is a demo assumption, not patient-reported severity."
                ),
                "features": list(COVID_FEATURE_IDS),
                "values": dict(COVID_COUNTERFACTUAL_VALUES),
            },
        }


_model_cache: dict[tuple[int, int, int, float], CommuteNddModel] = {}
_model_lock = Lock()


def get_commute_ndd_model(
    *,
    n_samples: int = DEFAULT_N_SAMPLES,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    random_state: int = RANDOM_STATE,
    contamination: float = DEFAULT_CONTAMINATION,
) -> CommuteNddModel:
    """Return the cached model for these parameters, fitting it on first use."""

    key = (int(n_samples), int(n_estimators), int(random_state), float(contamination))
    with _model_lock:
        model = _model_cache.get(key)
        if model is None:
            model = CommuteNddModel(
                n_samples=n_samples,
                n_estimators=n_estimators,
                random_state=random_state,
                contamination=contamination,
            )
            _model_cache[key] = model
        return model


def reset_commute_ndd_model() -> None:
    """Clear the process-wide model cache (tests/operators only)."""

    with _model_lock:
        _model_cache.clear()


def _reset_commute_ndd_model_for_tests() -> None:
    reset_commute_ndd_model()
