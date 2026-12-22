#!/usr/bin/env python3
"""Standalone worker for the COMMUTE Fraunhofer prediction route.

This script runs inside the isolated model environment (the environment that
provides ``causurv``, ``missforest``, ``shap``, ``xgboost``, and the matching
scikit-learn version). It reads one JSON request from stdin, loads the
operator-supplied artifacts from the paths in that request, and writes one JSON
object to stdout. It does not import FastAPI or any dashboard backend module.

Request shape::

    {
      "model_dir": "/trusted/models/commute-fraunhofer/second-wave",
      "components": {
        "imputer": ".../imputer.pkl",
        "hte_learner": ".../hte_learner/pickle.pkl",
        "explainer": ".../explainer.pkl",
        "isolation_forest": ".../isolation_forest.pkl"
      },
      "estimand": "cif_diff",
      "cause": 1,
      "horizon": 601.2987772461456,
      "features": { "<22 raw route feature ids>": <number> }
    }

The worker validates the fitted model feature order from
``hte_learner/fitted.json`` and the serialized learner configuration from
``hte_learner/config.json``. The fitted MissForest imputer is loaded and
validated, but it is deliberately never invoked: its training column order
contains the training outcome columns ``endpoint`` and ``time_to_endpoint``,
which are not route inputs and must not be fabricated.
"""

from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path
from typing import Any


COMPONENT_NAMES = ("imputer", "hte_learner", "explainer", "isolation_forest")
TRAINING_OUTCOME_COLUMNS = ("endpoint", "time_to_endpoint")

# The 16 non-one-hot model columns, in fitted model order.
DIRECT_MODEL_FEATURE_IDS = (
    "age_at_index",
    "sex",
    "num_visits",
    "days_since_last_visit",
    "bmi",
    "no2",
    "sleep_duration",
    "deprivation",
    "blood_pressure_diastolic",
    "blood_pressure_systolic",
    "pm2510",
    "diabetes",
    "hearing_impairment",
    "depression",
    "cardiovascular_disease",
    "obesity",
)

# Each one-hot child column maps back to its raw route feature and the option
# value represented by that child column. Reference categories are the option
# values that produce all-zero child columns.
ONE_HOT_COLUMN_SOURCES: dict[str, tuple[str, float]] = {
    "income_2.0": ("income", 2.0),
    "income_3.0": ("income", 3.0),
    "income_4.0": ("income", 4.0),
    "income_5.0": ("income", 5.0),
    "sleep_insomnia_2.0": ("sleep_insomnia", 2.0),
    "sleep_insomnia_3.0": ("sleep_insomnia", 3.0),
    "smoking_curr_1.0": ("smoking_curr", 1.0),
    "smoking_curr_2.0": ("smoking_curr", 2.0),
    "smoking_prev_2.0": ("smoking_prev", 2.0),
    "smoking_prev_3.0": ("smoking_prev", 3.0),
    "smoking_prev_4.0": ("smoking_prev", 4.0),
    "education_2.0": ("education", 2.0),
    "education_3.0": ("education", 3.0),
    "education_4.0": ("education", 4.0),
    "education_5.0": ("education", 5.0),
    "education_6.0": ("education", 6.0),
}

ONE_HOT_GROUPS = ("income", "sleep_insomnia", "smoking_curr", "smoking_prev", "education")
ONE_HOT_REFERENCE_VALUES = {
    "income": 1.0,
    "sleep_insomnia": 1.0,
    "smoking_curr": 0.0,
    "smoking_prev": 1.0,
    "education": 1.0,
}
ONE_HOT_ALLOWED_VALUES = {
    "income": {1.0, 2.0, 3.0, 4.0, 5.0},
    "sleep_insomnia": {1.0, 2.0, 3.0},
    "smoking_curr": {0.0, 1.0, 2.0},
    "smoking_prev": {1.0, 2.0, 3.0, 4.0},
    "education": {1.0, 2.0, 3.0, 4.0, 5.0, 6.0},
}
BINARY_FEATURE_IDS = (
    "exposed",
    "sex",
    "diabetes",
    "hearing_impairment",
    "depression",
    "cardiovascular_disease",
    "obesity",
)

MODEL_FEATURE_IDS = DIRECT_MODEL_FEATURE_IDS + tuple(ONE_HOT_COLUMN_SOURCES)
RAW_FEATURE_IDS = (
    "exposed",
    *DIRECT_MODEL_FEATURE_IDS,
    *ONE_HOT_GROUPS,
)
ISOLATION_FOREST_FEATURE_IDS = (
    "age_at_index",
    "sex",
    "diabetes",
    "obesity",
    "depression",
    "cardiovascular_disease",
    "bmi",
    "blood_pressure_systolic",
    "blood_pressure_diastolic",
)


class WorkerError(RuntimeError):
    """Raised when a request, artifact, or model output is invalid."""


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WorkerError(f"{name} must be numeric.")
    number = float(value)
    if not math.isfinite(number):
        raise WorkerError(f"{name} must be finite.")
    return number


def _validate_columns(
    label: str,
    columns: list[str],
    expected: tuple[str, ...],
) -> None:
    if len(columns) != len(set(columns)):
        raise WorkerError(f"{label} feature columns contain duplicates.")
    unknown = sorted(set(columns) - set(expected))
    missing = [column for column in expected if column not in columns]
    if unknown or missing:
        details = []
        if unknown:
            details.append(f"unexpected {', '.join(unknown)}")
        if missing:
            details.append(f"missing {', '.join(missing)}")
        raise WorkerError(f"{label} feature columns do not match the model schema: {'; '.join(details)}.")


def validate_raw_features(features: Any) -> dict[str, float]:
    """Validate the 22 raw route features and return finite floats."""

    if not isinstance(features, dict):
        raise WorkerError("Request field 'features' must be a JSON object.")
    for column in TRAINING_OUTCOME_COLUMNS:
        if column in features:
            raise WorkerError(
                f"Training outcome column '{column}' must not be supplied to the route."
            )
    unknown = sorted(set(features) - set(RAW_FEATURE_IDS))
    if unknown:
        raise WorkerError(f"Unknown route feature(s): {', '.join(unknown)}.")
    missing = [feature_id for feature_id in RAW_FEATURE_IDS if feature_id not in features]
    if missing:
        raise WorkerError(f"Missing route feature(s): {', '.join(missing)}.")

    cleaned: dict[str, float] = {}
    for feature_id in RAW_FEATURE_IDS:
        cleaned[feature_id] = _finite_number(
            features[feature_id], f"Feature '{feature_id}'"
        )

    allowed_options: dict[str, set[float]] = {
        **ONE_HOT_ALLOWED_VALUES,
        **{feature_id: {0.0, 1.0} for feature_id in BINARY_FEATURE_IDS},
    }
    for feature_id, allowed in allowed_options.items():
        if cleaned[feature_id] not in allowed:
            allowed_text = ", ".join(str(value) for value in sorted(allowed))
            raise WorkerError(
                f"Feature '{feature_id}' value {cleaned[feature_id]} is not one of: {allowed_text}."
            )
    return cleaned


def _model_value_for_column(column: str, features: dict[str, float]) -> float:
    if column in DIRECT_MODEL_FEATURE_IDS:
        return features[column]
    source = ONE_HOT_COLUMN_SOURCES.get(column)
    if source is None:
        raise WorkerError(f"Unsupported model feature column '{column}'.")
    raw_feature_id, option_value = source
    return 1.0 if features[raw_feature_id] == option_value else 0.0


def build_input_rows(
    raw_features: Any,
    *,
    model_feature_columns: list[str] | tuple[str, ...] | None = None,
    isolation_forest_columns: list[str] | tuple[str, ...] | None = None,
) -> dict[str, list[float]]:
    """Build the exact input vectors for all three model components."""

    features = validate_raw_features(raw_features)
    model_columns = list(
        MODEL_FEATURE_IDS if model_feature_columns is None else model_feature_columns
    )
    iso_columns = list(
        ISOLATION_FOREST_FEATURE_IDS
        if isolation_forest_columns is None
        else isolation_forest_columns
    )
    _validate_columns("TLearner", model_columns, MODEL_FEATURE_IDS)
    _validate_columns(
        "IsolationForest", iso_columns, ISOLATION_FOREST_FEATURE_IDS
    )

    model_values = [
        _model_value_for_column(column, features) for column in model_columns
    ]
    return {
        "model": model_values,
        "explainer": [features["exposed"], *model_values],
        "isolation_forest": [features[column] for column in iso_columns],
    }


def raw_feature_for_column(column: str) -> str:
    """Map a model/explainer column back to its raw route feature id."""

    if column == "exposed":
        return "exposed"
    if column in DIRECT_MODEL_FEATURE_IDS:
        return column
    source = ONE_HOT_COLUMN_SOURCES.get(column)
    if source is not None:
        return source[0]
    raise WorkerError(f"Unsupported explainer feature column '{column}'.")


def aggregate_shap_values(
    shap_values: list[float],
    explainer_columns: list[str],
) -> dict[str, float]:
    """Sum one-hot child SHAP values back to the 22 raw route feature ids."""

    if len(shap_values) != len(explainer_columns):
        raise WorkerError(
            "SHAP values and explainer feature columns have different lengths."
        )
    totals = {feature_id: 0.0 for feature_id in RAW_FEATURE_IDS}
    for column, value in zip(explainer_columns, shap_values):
        raw_feature_id = raw_feature_for_column(column)
        totals[raw_feature_id] += _finite_number(value, f"SHAP value for '{column}'")
    return totals


def validate_imputer(imputer: Any) -> dict[str, Any]:
    """Load-time validation for the fitted imputer without invoking it."""

    column_order = getattr(imputer, "column_order", None)
    if column_order is None or isinstance(column_order, (str, bytes, dict)):
        raise WorkerError("imputer.pkl does not expose a non-empty column_order sequence.")
    try:
        columns = list(column_order)
    except TypeError as exc:
        raise WorkerError(
            "imputer.pkl does not expose a non-empty column_order sequence."
        ) from exc
    if not columns:
        raise WorkerError("imputer.pkl does not expose a non-empty column_order sequence.")
    if not all(isinstance(column, str) and column for column in columns):
        raise WorkerError("imputer.pkl column_order must contain non-empty strings.")
    if not callable(getattr(imputer, "transform", None)):
        raise WorkerError("imputer.pkl does not expose a callable transform method.")
    training_outcome_columns = [
        column for column in TRAINING_OUTCOME_COLUMNS if column in columns
    ]
    return {
        "loaded": True,
        "used": False,
        "column_order": columns,
        "training_outcome_columns": training_outcome_columns,
    }


def _resolve_component_paths(model_dir: Path, raw_components: Any) -> dict[str, Path]:
    if not isinstance(raw_components, dict):
        raise WorkerError("Request field 'components' must be a JSON object.")
    unknown = sorted(set(raw_components) - set(COMPONENT_NAMES))
    missing = [name for name in COMPONENT_NAMES if name not in raw_components]
    if unknown or missing:
        details = []
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        if missing:
            details.append(f"missing {', '.join(missing)}")
        raise WorkerError(f"Request field 'components' is invalid: {'; '.join(details)}.")

    resolved: dict[str, Path] = {}
    for name in COMPONENT_NAMES:
        raw_path = raw_components[name]
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise WorkerError(f"Component '{name}' path must be a non-empty string.")
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = model_dir / candidate
        candidate = candidate.resolve()
        if not candidate.is_relative_to(model_dir):
            raise WorkerError(
                f"Component '{name}' path must stay inside the configured model directory."
            )
        if not candidate.is_file():
            raise WorkerError(f"Component '{name}' file does not exist: {candidate}.")
        resolved[name] = candidate
    return resolved


def _read_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise WorkerError(f"Unable to read {label} at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise WorkerError(f"Invalid JSON in {label} at {path}: {exc}") from exc


def _load_pickle(path: Path, label: str) -> Any:
    try:
        with path.open("rb") as handle:
            return pickle.load(handle)
    except Exception as exc:
        raise WorkerError(
            f"Unable to load {label} artifact at {path}: {type(exc).__name__}: {exc}"
        ) from exc


def run_worker(payload: Any) -> dict[str, Any]:
    """Execute one inference request and return the JSON-serializable response."""

    if not isinstance(payload, dict):
        raise WorkerError("Worker request must be a JSON object.")
    required_keys = (
        "model_dir",
        "components",
        "estimand",
        "cause",
        "horizon",
        "features",
    )
    missing_keys = [key for key in required_keys if key not in payload]
    if missing_keys:
        raise WorkerError(f"Worker request is missing field(s): {', '.join(missing_keys)}.")

    raw_model_dir = payload["model_dir"]
    if not isinstance(raw_model_dir, str) or not raw_model_dir.strip():
        raise WorkerError("Request field 'model_dir' must be a non-empty string.")
    model_dir = Path(raw_model_dir).expanduser().resolve()
    if not model_dir.is_dir():
        raise WorkerError(f"Configured model directory does not exist: {model_dir}.")
    artifact_paths = _resolve_component_paths(model_dir, payload["components"])

    estimand = payload["estimand"]
    if not isinstance(estimand, str) or not estimand.strip():
        raise WorkerError("Request field 'estimand' must be a non-empty string.")
    cause = payload["cause"]
    if isinstance(cause, bool) or not isinstance(cause, int) or cause < 1:
        raise WorkerError("Request field 'cause' must be a positive integer.")
    horizon = _finite_number(payload["horizon"], "Request field 'horizon'")
    if horizon <= 0:
        raise WorkerError("Request field 'horizon' must be positive.")

    fitted_path = artifact_paths["hte_learner"].parent / "fitted.json"
    config_path = artifact_paths["hte_learner"].parent / "config.json"
    fitted = _read_json(fitted_path, "hte_learner/fitted.json")
    learner_config = _read_json(config_path, "hte_learner/config.json")
    if not isinstance(fitted, dict):
        raise WorkerError("hte_learner/fitted.json must be a JSON object.")
    if not isinstance(learner_config, dict):
        raise WorkerError("hte_learner/config.json must be a JSON object.")

    fitted_columns = fitted.get("feature_names_in_")
    if not isinstance(fitted_columns, list) or not all(
        isinstance(column, str) and column for column in fitted_columns
    ):
        raise WorkerError(
            "hte_learner/fitted.json must define a 'feature_names_in_' list of strings."
        )
    model_columns = list(fitted_columns)
    _validate_columns("fitted TLearner", model_columns, MODEL_FEATURE_IDS)

    imputer = _load_pickle(artifact_paths["imputer"], "imputer")
    imputer_info = validate_imputer(imputer)
    learner = _load_pickle(artifact_paths["hte_learner"], "hte_learner")
    if not callable(getattr(learner, "predict_hte", None)):
        raise WorkerError("hte_learner/pickle.pkl does not expose predict_hte().")
    learner_columns = getattr(learner, "feature_names_in_", None)
    if learner_columns is not None:
        serialized_columns = [str(column) for column in learner_columns]
        if serialized_columns != model_columns:
            raise WorkerError(
                "hte_learner/pickle.pkl feature_names_in_ does not match fitted.json."
            )

    explainer = _load_pickle(artifact_paths["explainer"], "explainer")
    if not callable(getattr(explainer, "shap_values", None)):
        raise WorkerError("explainer.pkl does not expose shap_values().")
    isolation_forest = _load_pickle(
        artifact_paths["isolation_forest"], "isolation_forest"
    )
    if not callable(getattr(isolation_forest, "predict", None)):
        raise WorkerError("isolation_forest.pkl does not expose predict().")
    saved_iso_columns = getattr(isolation_forest, "feature_names_in_", None)
    if saved_iso_columns is None:
        iso_columns = list(ISOLATION_FOREST_FEATURE_IDS)
    else:
        iso_columns = [str(column) for column in saved_iso_columns]
        _validate_columns(
            "IsolationForest", iso_columns, ISOLATION_FOREST_FEATURE_IDS
        )

    rows = build_input_rows(
        payload["features"],
        model_feature_columns=model_columns,
        isolation_forest_columns=iso_columns,
    )
    explainer_columns = ["exposed", *model_columns]

    # Import model-environment libraries only after request/artifact validation
    # so the script remains importable for pure-Python schema tests.
    import numpy as np
    import pandas as pd

    model_frame = pd.DataFrame([rows["model"]], columns=model_columns)
    explainer_frame = pd.DataFrame([rows["explainer"]], columns=explainer_columns)
    iso_frame = pd.DataFrame([rows["isolation_forest"]], columns=iso_columns)

    try:
        estimates = learner.predict_hte(
            model_frame,
            estimand=estimand,
            times=[horizon],
            cause=cause,
        )
    except Exception as exc:
        raise WorkerError(
            f"TLearner prediction failed: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        raw_values = np.asarray(estimates.values, dtype=float)
    except Exception as exc:
        raise WorkerError("TLearner returned malformed estimate values.") from exc
    if raw_values.size != 1:
        raise WorkerError(
            f"TLearner returned {raw_values.size} estimates for one horizon; expected 1."
        )
    estimate = _finite_number(float(raw_values.reshape(-1)[0]), "TLearner estimate")
    raw_times = getattr(estimates, "times", None)
    if raw_times is None:
        time_list = [horizon]
    else:
        time_array = np.asarray(raw_times, dtype=float).reshape(-1)
        if time_array.size != 1:
            raise WorkerError("TLearner returned an unexpected number of time points.")
        time_list = [_finite_number(float(value), "TLearner time") for value in time_array]
        if not math.isclose(time_list[0], horizon, rel_tol=1e-6, abs_tol=1e-6):
            raise WorkerError(
                f"TLearner returned time {time_list[0]} for requested horizon {horizon}."
            )

    try:
        raw_shap = explainer.shap_values(explainer_frame)
    except Exception as exc:
        raise WorkerError(
            f"SHAP explainer failed: {type(exc).__name__}: {exc}"
        ) from exc
    if isinstance(raw_shap, list):
        if len(raw_shap) != 1:
            raise WorkerError("SHAP explainer returned an unexpected number of outputs.")
        shap_array = np.asarray(raw_shap[0], dtype=float)
    else:
        shap_array = np.asarray(raw_shap, dtype=float)
    if shap_array.ndim == 2 and shap_array.shape[0] == 1:
        shap_row = shap_array[0]
    elif (
        shap_array.ndim == 3
        and shap_array.shape[0] == 1
        and shap_array.shape[2] == 1
    ):
        shap_row = shap_array[0, :, 0]
    else:
        raise WorkerError(f"SHAP explainer returned unexpected shape {shap_array.shape}.")
    if shap_row.size != len(explainer_columns):
        raise WorkerError(
            f"SHAP explainer returned {shap_row.size} values for "
            f"{len(explainer_columns)} columns."
        )
    shap_values = [
        _finite_number(float(value), f"SHAP value for '{column}'")
        for column, value in zip(explainer_columns, shap_row)
    ]
    aggregated = aggregate_shap_values(shap_values, explainer_columns)

    try:
        raw_prediction = isolation_forest.predict(iso_frame)
    except Exception as exc:
        raise WorkerError(
            f"Isolation forest failed: {type(exc).__name__}: {exc}"
        ) from exc
    prediction_array = np.asarray(raw_prediction).reshape(-1)
    if prediction_array.size != 1:
        raise WorkerError(
            f"Isolation forest returned {prediction_array.size} predictions; expected 1."
        )
    prediction_code = int(prediction_array[0])
    if prediction_code not in (1, -1):
        raise WorkerError(
            f"Isolation forest returned unexpected prediction code {prediction_code}."
        )
    anomaly = prediction_code == -1

    return {
        "ite": {
            "estimate": estimate,
            "time": time_list,
            "difference": [estimate],
            "estimand": estimand,
            "cause": cause,
        },
        "shap": {
            "columns": explainer_columns,
            "values": shap_values,
            "feature_contributions": [
                {"feature_id": feature_id, "shap_value": aggregated[feature_id]}
                for feature_id in RAW_FEATURE_IDS
            ],
        },
        "anomaly": bool(anomaly),
        "imputer": imputer_info,
        "model": {
            "learner": learner_config.get("learner")
            or f"{type(learner).__module__}.{type(learner).__qualname__}",
            "config_format_version": learner_config.get("format_version"),
            "model_feature_count": len(model_columns),
            "explainer_feature_count": len(explainer_columns),
            "isolation_forest_feature_count": len(iso_columns),
        },
    }


def main() -> int:
    try:
        raw_request = sys.stdin.read()
        if not raw_request.strip():
            raise WorkerError("Worker request must be JSON on stdin.")
        try:
            payload = json.loads(raw_request)
        except json.JSONDecodeError as exc:
            raise WorkerError(f"Invalid JSON request: {exc}") from exc
        result = run_worker(payload)
    except Exception as exc:
        sys.stderr.write(
            json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)
            + "\n"
        )
        return 1
    sys.stdout.write(json.dumps(result, allow_nan=False, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
