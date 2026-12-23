"""Standalone PREDICTOM inference worker.

The FastAPI backend launches this script with the model environment's Python
interpreter and no CLI arguments, sending one JSON request on stdin and reading
one JSON object from stdout. This module must not import FastAPI or any
backend application package.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import sys
from pathlib import Path
from typing import Any

LIFESTYLE4_MODEL_CODES = {
    0: 0,  # "Not active at all"
    1: 1,  # "Not very active"
    2: 2,  # "Pretty active"
    3: 3,  # "Very active"
}
EVENT_TO_INDEX = {"no_event": 0, "event_1": 1, "event_2": 2}

ROUTE_FEATURE_IDS = (
    "AGE",
    "SEX",
    "FHSQX_Dementia",
    "PREDMED3_HIGHBP",
    "PREDMED3_OBESITY",
    "PREDMED3_HIGHCHOL",
    "PREDMED3_DIAB",
    "depression",
    "PREDMED7",
    "LIFESTYLE1",
    "LIFESTYLE2",
    "RUD",
    "LIFESTYLE12",
    "LIFESTYLE4",
    "PREDMED5",
    "PREDMED6",
    "BAP",
    "vision_loss",
    "EDUCATION",
)
EDUCATION_MODEL_COLUMNS = ("EDU_1.0", "EDU_2.0", "EDU_3.0")

REQUIRED_JOBLIB_COMPONENTS = ("model", "scaler", "shap_surrogate")
NORMATIVE_CSV_COLUMNS = {
    "absolute_risk_thresholds": {"horizon", "p70", "p90", "n"},
    "age_norm_cif": {"horizon", "age_mid", "n", "n_events", "cif", "lo", "hi"},
    "cif_percentiles_by_age": {"age_mid", "percentile", "cif", "n"},
}
DAYS_PER_YEAR = 365.25


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run one PREDICTOM prediction. By default, read the JSON request "
            "from stdin and write the JSON response to stdout."
        )
    )
    parser.add_argument(
        "--input",
        "-i",
        default="-",
        help="Path to the JSON request, or '-' for stdin (default: stdin).",
    )
    parser.add_argument(
        "--output",
        "-o",
        default="-",
        help="Path to write the JSON response, or '-' for stdout (default: stdout).",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output for local debugging.",
    )
    return parser


def read_request(path: str) -> dict[str, Any]:
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"unable to read request from {path!r}: {exc}") from exc

    try:
        request = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"request is not valid JSON: {exc}") from exc
    if not isinstance(request, dict):
        raise ValueError("request must be a JSON object")
    return request


def write_response(path: str, response: dict[str, Any], *, pretty: bool) -> None:
    try:
        text = json.dumps(response, allow_nan=False, indent=2 if pretty else None)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"response is not valid finite JSON: {exc}") from exc

    payload = text + "\n"
    if path == "-":
        sys.stdout.write(payload)
        return
    try:
        Path(path).write_text(payload, encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"unable to write response to {path!r}: {exc}") from exc


def _as_finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def _as_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be an integer")
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"{label} must be an integer")
    return int(value)


def _component_path(components: dict[str, Any], name: str) -> Path:
    value = components.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"request.components.{name} must be a non-empty path")
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"component '{name}' does not exist: {path}")
    return path


def _prepare_model_features(
    raw_features: dict[str, Any],
    model_columns: list[str],
) -> dict[str, float]:
    """Map route feature values to the model's raw 21-column input dictionary."""
    features = dict(raw_features)

    if "LIFESTYLE4" in features:
        route_code = _as_integer(features["LIFESTYLE4"], "features.LIFESTYLE4")
        try:
            features["LIFESTYLE4"] = LIFESTYLE4_MODEL_CODES[route_code]
        except KeyError as exc:
            raise ValueError(
                f"unsupported features.LIFESTYLE4 value: {route_code!r}"
            ) from exc

    if "EDUCATION" in features:
        education = _as_integer(features["EDUCATION"], "features.EDUCATION")
        if education not in (1, 2, 3):
            raise ValueError(f"unsupported features.EDUCATION value: {education!r}")
        education_columns = [
            column for column in model_columns if column.startswith("EDU_")
        ]
        for column in education_columns:
            features[column] = 0.0
        education_column = f"EDU_{education}.0"
        if education_column in model_columns:
            features[education_column] = 1.0

    model_features: dict[str, float] = {}
    for column in model_columns:
        if column not in features:
            raise ValueError(f"request.features is missing model column {column!r}")
        model_features[column] = _as_finite_number(
            features[column], f"features.{column}"
        )

    return model_features


def _load_artifacts(
    components: dict[str, Any],
    *,
    joblib: Any,
) -> tuple[Any, Any, dict[str, Any]]:
    for name in REQUIRED_JOBLIB_COMPONENTS:
        _component_path(components, name)

    model = joblib.load(_component_path(components, "model"))
    scaler = joblib.load(_component_path(components, "scaler"))
    shap_bundle = joblib.load(_component_path(components, "shap_surrogate"))

    if not hasattr(model, "predict_proba"):
        raise ValueError("model artifact must expose predict_proba")
    if not hasattr(scaler, "transform"):
        raise ValueError("scaler artifact must expose transform")
    if not isinstance(shap_bundle, dict):
        raise ValueError("shap_surrogate artifact must be a dictionary")

    model_columns = shap_bundle.get("feature_columns")
    if (
        not isinstance(model_columns, list)
        or not model_columns
        or not all(isinstance(column, str) and column for column in model_columns)
    ):
        raise ValueError("shap_surrogate.feature_columns must be a non-empty string list")
    if len(set(model_columns)) != len(model_columns):
        raise ValueError("shap_surrogate.feature_columns contains duplicates")

    num_columns = shap_bundle.get("num_columns")
    if (
        not isinstance(num_columns, list)
        or not num_columns
        or not all(isinstance(column, str) and column for column in num_columns)
    ):
        raise ValueError("shap_surrogate.num_columns must be a non-empty string list")
    if len(set(num_columns)) != len(num_columns):
        raise ValueError("shap_surrogate.num_columns contains duplicates")
    unknown_scaled = [column for column in num_columns if column not in model_columns]
    if unknown_scaled:
        raise ValueError(
            "shap_surrogate.num_columns contains unknown columns: "
            f"{', '.join(unknown_scaled)}"
        )
    n_features_in = getattr(scaler, "n_features_in_", None)
    if n_features_in is not None and n_features_in != len(num_columns):
        raise ValueError(
            "scaler expects "
            f"{n_features_in} features but shap_surrogate.num_columns has "
            f"{len(num_columns)}"
        )
    if "surrogate" not in shap_bundle or not hasattr(
        shap_bundle["surrogate"], "predict"
    ):
        raise ValueError("shap_surrogate artifact is missing a usable surrogate")

    return model, scaler, shap_bundle


def _predict_risk(
    model: Any,
    scaled_frame: Any,
    *,
    horizon_days: float,
    risk_event: str,
) -> tuple[float, dict[str, float]]:
    classes = getattr(model, "classes_", None)
    if classes is None:
        class_names = list(EVENT_TO_INDEX)
    else:
        class_names = [str(name) for name in classes]
        if len(class_names) != len(set(class_names)):
            raise ValueError("model.classes_ contains duplicate event names")
    if risk_event not in class_names:
        raise ValueError(
            f"risk_event {risk_event!r} is not in model.classes_: {class_names!r}"
        )

    with contextlib.redirect_stdout(sys.stderr):
        probabilities = model.predict_proba(scaled_frame, time_horizon=horizon_days)

    import numpy as np

    array = np.asarray(probabilities, dtype=float)
    if array.ndim == 0:
        row = np.asarray([array.item()], dtype=float)
    elif array.ndim == 1:
        row = array
    elif array.ndim == 2:
        if array.shape[0] != 1:
            raise ValueError("worker expects exactly one prediction row")
        row = array[0]
    else:
        raise ValueError(
            f"unexpected model probability shape: {tuple(array.shape)!r}"
        )

    if len(row) != len(class_names):
        raise ValueError(
            f"model returned {len(row)} probabilities for {len(class_names)} classes"
        )
    if not np.all(np.isfinite(row)):
        raise ValueError("model returned non-finite probabilities")

    event_index = class_names.index(risk_event)
    risk = float(row[event_index])
    if not 0.0 <= risk <= 1.0:
        raise ValueError(f"model returned risk outside [0, 1]: {risk!r}")
    probabilities_by_event = {
        name: float(value) for name, value in zip(class_names, row)
    }
    return risk, probabilities_by_event


def _compute_shap(
    shap_bundle: dict[str, Any],
    raw_frame: Any,
    *,
    shap: Any,
) -> tuple[dict[str, float], float, dict[str, float], list[float]]:
    import numpy as np

    model_columns = list(shap_bundle["feature_columns"])
    surrogate = shap_bundle["surrogate"]

    with contextlib.redirect_stdout(sys.stderr):
        explainer = shap.TreeExplainer(surrogate)
        raw_values = explainer.shap_values(raw_frame)

    array = np.asarray(raw_values, dtype=float)
    if array.ndim == 1 and array.shape[0] == len(model_columns):
        row = array
    elif array.ndim == 2 and array.shape[0] == 1:
        row = array[0]
    elif array.ndim == 3 and array.shape[0] == 1 and array.shape[2] == 1:
        row = array[0, :, 0]
    else:
        raise ValueError(
            f"unexpected surrogate SHAP shape: {tuple(array.shape)!r}"
        )
    if len(row) != len(model_columns):
        raise ValueError(
            f"surrogate returned {len(row)} SHAP values for {len(model_columns)} columns"
        )
    if not np.all(np.isfinite(row)):
        raise ValueError("surrogate returned non-finite SHAP values")

    expected_array = np.asarray(explainer.expected_value, dtype=float).reshape(-1)
    if expected_array.size != 1 or not math.isfinite(float(expected_array[0])):
        raise ValueError("surrogate expected_value must be one finite number")
    expected_value = float(expected_array[0])

    contributions = {feature_id: 0.0 for feature_id in ROUTE_FEATURE_IDS}
    covered: set[str] = set()
    for column, value in zip(model_columns, row):
        if column in ROUTE_FEATURE_IDS:
            feature_id = column
        elif column.startswith("EDU_") and column.endswith(".0"):
            feature_id = "EDUCATION"
        else:
            raise ValueError(f"unsupported SHAP model column: {column!r}")
        covered.add(feature_id)
        contributions[feature_id] += float(value)

    missing = [feature_id for feature_id in ROUTE_FEATURE_IDS if feature_id not in covered]
    if missing:
        raise ValueError(
            "surrogate SHAP output does not cover route features: "
            f"{', '.join(missing)}"
        )

    fidelity: dict[str, float] = {}
    raw_fidelity = shap_bundle.get("fidelity")
    if isinstance(raw_fidelity, dict):
        for key, value in raw_fidelity.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = float(value)
            if math.isfinite(number):
                fidelity[str(key)] = number

    return contributions, expected_value, fidelity, [float(value) for value in row]


def _load_normative(paths: dict[str, Path]) -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    frames: dict[str, Any] = {}
    for name, required_columns in NORMATIVE_CSV_COLUMNS.items():
        try:
            frame = pd.read_csv(paths[name])
        except Exception as exc:
            raise ValueError(f"unable to read normative CSV '{name}': {exc}") from exc
        if frame.empty:
            raise ValueError(f"normative CSV '{name}' has no data rows")

        missing = sorted(required_columns - set(frame.columns))
        if missing:
            raise ValueError(
                f"normative CSV '{name}' is missing columns: {', '.join(missing)}"
            )

        frame = frame.copy()
        for column in required_columns:
            try:
                frame[column] = pd.to_numeric(frame[column], errors="raise")
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"normative CSV '{name}' column '{column}' is not numeric"
                ) from exc
            values = frame[column].to_numpy(dtype=float)
            if not np.all(np.isfinite(values)):
                raise ValueError(
                    f"normative CSV '{name}' column '{column}' has non-finite values"
                )

        if name == "absolute_risk_thresholds":
            if frame["horizon"].duplicated().any():
                raise ValueError(
                    "normative CSV 'absolute_risk_thresholds' has duplicate horizons"
                )
        elif name == "age_norm_cif":
            if frame.duplicated(subset=["horizon", "age_mid"]).any():
                raise ValueError(
                    "normative CSV 'age_norm_cif' has duplicate horizon/age_mid rows"
                )
        elif name == "cif_percentiles_by_age":
            if frame.duplicated(subset=["age_mid", "percentile"]).any():
                raise ValueError(
                    "normative CSV 'cif_percentiles_by_age' has duplicate "
                    "age_mid/percentile rows"
                )
        frames[name] = frame

    return frames


def _select_horizon_row(
    frame: Any,
    requested_horizon: float,
    *,
    label: str,
) -> tuple[Any, float, bool]:
    import numpy as np

    horizons = frame["horizon"].to_numpy(dtype=float)
    unique_horizons = np.unique(horizons)
    if unique_horizons.size == 0:
        raise ValueError(f"normative CSV '{label}' has no horizon values")

    exact_mask = np.isclose(unique_horizons, requested_horizon, rtol=1e-9, atol=1e-9)
    if np.any(exact_mask):
        selected_horizon = float(unique_horizons[exact_mask][0])
        exact = True
    else:
        distances = np.abs(unique_horizons - requested_horizon)
        min_distance = float(distances.min())
        selected_horizon = float(
            unique_horizons[np.isclose(distances, min_distance, rtol=0.0, atol=1e-9)][0]
        )
        exact = False

    rows = frame.loc[np.isclose(horizons, selected_horizon)]
    return rows.iloc[0], selected_horizon, exact


def _select_age_rows(
    frame: Any,
    age: float,
    *,
    label: str,
) -> tuple[float, Any]:
    distances = (frame["age_mid"].astype(float) - age).abs()
    min_distance = float(distances.min())
    candidates = frame.loc[
        (distances - min_distance).abs() <= 1e-9
    ]
    age_mids = sorted(float(value) for value in candidates["age_mid"].unique())
    if not age_mids:
        raise ValueError(f"normative CSV '{label}' has no ages to match")
    matched_age = age_mids[0]
    rows = frame.loc[
        (frame["age_mid"].astype(float) - matched_age).abs() <= 1e-9
    ]
    return matched_age, rows


def _build_normative(
    frames: dict[str, Any],
    *,
    age: float,
    risk: float,
    horizon_years: float,
) -> dict[str, Any]:
    import numpy as np

    thresholds = frames["absolute_risk_thresholds"]
    age_norm = frames["age_norm_cif"]
    percentiles = frames["cif_percentiles_by_age"]

    threshold_row, threshold_horizon, threshold_exact = _select_horizon_row(
        thresholds, horizon_years, label="absolute_risk_thresholds"
    )
    p70 = float(threshold_row["p70"])
    p90 = float(threshold_row["p90"])
    if p70 > p90:
        raise ValueError("absolute_risk_thresholds p70 must not exceed p90")
    if risk < p70:
        threshold_category = "below_p70"
        threshold_description = "Below the 70th-percentile absolute-risk threshold"
    elif risk < p90:
        threshold_category = "p70_to_p90"
        threshold_description = (
            "Between the 70th- and 90th-percentile absolute-risk thresholds"
        )
    else:
        threshold_category = "at_or_above_p90"
        threshold_description = (
            "At or above the 90th-percentile absolute-risk threshold"
        )

    _, age_norm_horizon, age_norm_exact = _select_horizon_row(
        age_norm, horizon_years, label="age_norm_cif"
    )
    age_norm_horizon_frame = age_norm.loc[
        np.isclose(age_norm["horizon"].to_numpy(dtype=float), age_norm_horizon)
    ]

    matched_age_norm, age_norm_rows = _select_age_rows(
        age_norm_horizon_frame, age, label="age_norm_cif"
    )
    age_norm_row = age_norm_rows.iloc[0]
    age_norm_cif = float(age_norm_row["cif"])
    age_norm_lo = float(age_norm_row["lo"])
    age_norm_hi = float(age_norm_row["hi"])
    age_norm_min = float(age_norm["age_mid"].min())
    age_norm_max = float(age_norm["age_mid"].max())
    within_age_norm_ci = age_norm_lo <= risk <= age_norm_hi

    matched_age_percentiles, percentile_rows = _select_age_rows(
        percentiles, age, label="cif_percentiles_by_age"
    )
    percentile_rows = percentile_rows.sort_values("percentile", kind="mergesort")
    percentile_values = percentile_rows["percentile"].to_numpy(dtype=float)
    percentile_cifs = percentile_rows["cif"].to_numpy(dtype=float)
    if len(percentile_rows) < 2:
        raise ValueError(
            "normative CSV 'cif_percentiles_by_age' needs at least two rows per age"
        )
    if np.any(np.diff(percentile_cifs) < -1e-12):
        raise ValueError(
            "normative CSV 'cif_percentiles_by_age' CIF values must be non-decreasing"
        )
    percentile_rank = float(
        np.interp(
            risk,
            percentile_cifs,
            percentile_values,
            left=float(percentile_values[0]),
            right=float(percentile_values[-1]),
        )
    )
    percentile_rank = min(100.0, max(0.0, percentile_rank))

    return {
        "risk": float(risk),
        "age": float(age),
        "requested_horizon_years": float(horizon_years),
        "method": {
            "age_matching": "nearest_age_midpoint_per_table",
            "horizon_matching": "exact_match_else_nearest_available",
            "percentile_estimation": (
                "linear_interpolation_over_age_specific_percentile_cifs"
            ),
        },
        "absolute_thresholds": {
            "horizon_years": float(threshold_horizon),
            "horizon_matched_exactly": bool(threshold_exact),
            "p70": p70,
            "p90": p90,
            "n": int(round(float(threshold_row["n"]))),
            "category": threshold_category,
            "description": threshold_description,
            "above_p70": bool(risk >= p70),
            "above_p90": bool(risk >= p90),
        },
        "age_norm_cif": {
            "horizon_years": float(age_norm_horizon),
            "horizon_matched_exactly": bool(age_norm_exact),
            "age_mid": float(matched_age_norm),
            "age_delta": float(age - matched_age_norm),
            "age_within_reference_range": bool(
                age_norm_min <= age <= age_norm_max
            ),
            "n": int(round(float(age_norm_row["n"]))),
            "n_events": int(round(float(age_norm_row["n_events"]))),
            "cif": age_norm_cif,
            "lo": age_norm_lo,
            "hi": age_norm_hi,
            "risk_minus_cif": float(risk - age_norm_cif),
            "risk_ratio_to_cif": (
                float(risk / age_norm_cif) if age_norm_cif > 0 else None
            ),
            "above_cif": bool(risk >= age_norm_cif),
            "within_ci": bool(within_age_norm_ci),
        },
        "age_percentiles": {
            "age_mid": float(matched_age_percentiles),
            "age_delta": float(age - matched_age_percentiles),
            "age_within_reference_range": bool(
                float(percentiles["age_mid"].min())
                <= age
                <= float(percentiles["age_mid"].max())
            ),
            "n": int(round(float(percentile_rows.iloc[0]["n"]))),
            "percentile": percentile_rank,
            "percentile_min": float(percentile_values[0]),
            "percentile_max": float(percentile_values[-1]),
            "inside_reference_range": bool(
                float(percentile_cifs[0]) <= risk <= float(percentile_cifs[-1])
            ),
        },
    }


def evaluate_request(request: dict[str, Any]) -> dict[str, Any]:
    """Validate the request and return the worker response."""
    import joblib
    import pandas as pd
    import shap

    features = request.get("features")
    if not isinstance(features, dict):
        raise ValueError("request.features must be a JSON object")

    components = request.get("components")
    if not isinstance(components, dict):
        raise ValueError("request.components must be a JSON object")

    risk_event = request.get("risk_event")
    if risk_event not in EVENT_TO_INDEX:
        raise ValueError(f"unsupported risk_event: {risk_event!r}")

    try:
        horizon_years = float(request["horizon_years"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("request.horizon_years must be a number") from exc
    if not math.isfinite(horizon_years) or horizon_years <= 0:
        raise ValueError("request.horizon_years must be positive and finite")

    model, scaler, shap_bundle = _load_artifacts(components, joblib=joblib)
    model_columns = list(shap_bundle["feature_columns"])
    num_columns = list(shap_bundle["num_columns"])

    model_features = _prepare_model_features(features, model_columns)
    raw_frame = pd.DataFrame(
        [[model_features[column] for column in model_columns]],
        columns=model_columns,
    )
    scaled_frame = raw_frame.copy()
    scaled_columns = raw_frame[num_columns].to_numpy(dtype=float)
    with contextlib.redirect_stdout(sys.stderr):
        scaled_frame[num_columns] = scaler.transform(scaled_columns)

    horizon_days = float(horizon_years * DAYS_PER_YEAR)
    risk_value, probabilities = _predict_risk(
        model,
        scaled_frame,
        horizon_days=horizon_days,
        risk_event=risk_event,
    )
    contributions, expected_value, fidelity, raw_shap = _compute_shap(
        shap_bundle,
        raw_frame,
        shap=shap,
    )

    normative_paths = {
        name: _component_path(components, name)
        for name in NORMATIVE_CSV_COLUMNS
    }
    normative_frames = _load_normative(normative_paths)
    age = _as_finite_number(features.get("AGE"), "features.AGE")
    normative = _build_normative(
        normative_frames,
        age=age,
        risk=risk_value,
        horizon_years=horizon_years,
    )

    feature_contributions = [
        {
            "feature_id": feature_id,
            "shap_value": float(contributions[feature_id]),
        }
        for feature_id in ROUTE_FEATURE_IDS
    ]

    return {
        "risk": {
            "event": risk_event,
            "horizon_years": float(horizon_years),
            "horizon_days": horizon_days,
            "value": float(risk_value),
            "probabilities": probabilities,
        },
        "shap": {
            "columns": model_columns,
            "values": raw_shap,
            "feature_contributions": feature_contributions,
            "expected_value": expected_value,
            "surrogate_fidelity": fidelity,
        },
        "normative": normative,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    try:
        request = read_request(args.input)
        response = evaluate_request(request)
        write_response(args.output, response, pretty=args.pretty)
    except Exception as exc:  # keep stdout clean for the provider contract
        print(f"predictom_worker: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
