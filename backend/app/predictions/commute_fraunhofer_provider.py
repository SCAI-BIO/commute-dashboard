"""Provider for the file-backed COMMUTE Fraunhofer prediction route.

The dashboard backend process never imports ``causurv``, ``missforest``,
``xgboost``, or the model environment's scikit-learn/SHAP packages. Instead,
this provider validates trusted operator-supplied artifact paths under
``settings.models_dir`` and executes the tracked standalone worker script with
the model environment's Python interpreter. Feature values cross the process
boundary as JSON; the worker returns JSON only.

Model artifact paths are configuration, never request data. Every HTTP request
supplies feature values only, and all artifact paths are resolved from
``settings.models_dir`` plus the route's relative configuration.
"""

from __future__ import annotations

import json
import logging
import math
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from pydantic import ValidationError

from ..schemas.prediction_envelope import OutputBlock, OutputDescriptor
from ..settings import get_backend_settings
from .base import (
    InvalidProviderConfigError,
    PredictionError,
    PredictionRoute,
    RouteDescriptor,
    RouteOutputError,
)
from .components import ComponentLoadError
from .config import RouteConfig
from .features import FeatureSchema, validate_feature_schemas


logger = logging.getLogger("commute.api")

PROVIDER_ID = "commute_fraunhofer"
DEFAULT_FEATURE_SET = "commute_fraunhofer"
SUPPORTED_ESTIMAND = "cif_diff"
COMPONENT_NAMES = ("imputer", "hte_learner", "explainer", "isolation_forest")
REQUIRED_METADATA_FILES = ("fitted.json", "config.json")
WORKER_TIMEOUT_SECONDS = 60.0

ITE_LABEL = "Individualized treatment effect (CIF difference)"
SHAP_LABEL = "Feature contributions (SHAP)"
ANOMALY_LABEL = "Anomaly flag (yes/no)"

DISCLAIMER = (
    "COMMUTE Fraunhofer prediction route. Estimates are model-based and not "
    "validated clinical predictions. Do not use for diagnosis, prognosis, or "
    "treatment decisions."
)

_FEATURE_SET_PATHS: dict[str, Path] = {
    "commute_fraunhofer": Path(__file__).resolve().parents[1]
    / "defaults"
    / "commute_fraunhofer_feature_definitions.json",
}

_WORKER_SCRIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "commute_fraunhofer_worker.py"
)

_RAW_FEATURE_IDS = (
    "exposed",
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
    "income",
    "sleep_insomnia",
    "smoking_curr",
    "smoking_prev",
    "education",
)

_REQUIRED_CONFIG_KEYS = (
    "model_dir",
    "model_env_dir",
    "components",
    "feature_set",
    "estimand",
    "cause",
    "horizon",
)
_ALLOWED_CONFIG_KEYS = set(_REQUIRED_CONFIG_KEYS)


class CommuteFraunhoferWorkerError(RouteOutputError):
    """Raised when the isolated model-environment worker fails."""


@dataclass(frozen=True)
class _ResolvedFraunhoferConfig:
    feature_set: str
    estimand: str
    cause: int
    horizon: float
    model_dir: Path
    model_env_dir: Path
    python_executable: Path
    worker_script: Path
    component_paths: dict[str, Path]
    component_rel_paths: dict[str, str]
    model_dir_label: str
    model_env_dir_label: str


def load_route_feature_set(feature_set_id: str) -> list[FeatureSchema]:
    """Load a provider-owned COMMUTE Fraunhofer feature catalog by name."""

    try:
        path = _FEATURE_SET_PATHS[feature_set_id]
    except KeyError as exc:
        available = ", ".join(sorted(_FEATURE_SET_PATHS))
        raise InvalidProviderConfigError(
            f"Unknown route feature set '{feature_set_id}'. Available feature sets: {available}."
        ) from exc

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidProviderConfigError(
            f"Unable to read route feature set '{feature_set_id}' from {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise InvalidProviderConfigError(
            f"Invalid JSON in route feature set '{feature_set_id}' ({path}): {exc}"
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise InvalidProviderConfigError(
            f"Route feature set '{feature_set_id}' must be an object with a 'features' list."
        )
    if not payload["features"]:
        raise InvalidProviderConfigError(
            f"Route feature set '{feature_set_id}' must declare at least one feature."
        )

    try:
        features = [FeatureSchema.model_validate(item) for item in payload["features"]]
        validate_feature_schemas(features)
    except (ValidationError, ValueError) as exc:
        raise InvalidProviderConfigError(
            f"Invalid feature schema in route feature set '{feature_set_id}': {exc}"
        ) from exc

    feature_ids = {feature.id for feature in features}
    expected_ids = set(_RAW_FEATURE_IDS)
    if feature_ids != expected_ids:
        missing = sorted(expected_ids - feature_ids)
        unknown = sorted(feature_ids - expected_ids)
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        raise InvalidProviderConfigError(
            f"Route feature set '{feature_set_id}' must declare exactly the 22 "
            f"raw model features: {'; '.join(details)}."
        )
    return features


def _relative_config_text(config: dict[str, Any], key: str) -> str:
    value = config.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidProviderConfigError(
            f"commute_fraunhofer config key '{key}' must be a non-empty string."
        )
    stripped = value.strip()
    path = Path(stripped)
    if path.is_absolute() or ".." in path.parts:
        raise InvalidProviderConfigError(
            f"commute_fraunhofer config key '{key}' must be a relative path under "
            "the configured models directory without '..' segments."
        )
    return stripped


def _resolve_under(root: Path, relative: str, label: str) -> Path:
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise InvalidProviderConfigError(
            f"commute_fraunhofer {label} must resolve inside the configured models directory."
        )
    return candidate


def _component_rel_paths(config: dict[str, Any]) -> dict[str, str]:
    raw_components = config.get("components")
    if not isinstance(raw_components, dict):
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'components' must be an object mapping "
            f"{', '.join(COMPONENT_NAMES)} to relative artifact paths."
        )
    unknown = sorted(set(raw_components) - set(COMPONENT_NAMES))
    missing = [name for name in COMPONENT_NAMES if name not in raw_components]
    if unknown or missing:
        details = []
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        if missing:
            details.append(f"missing {', '.join(missing)}")
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'components' is invalid: "
            f"{'; '.join(details)}."
        )
    paths: dict[str, str] = {}
    for name in COMPONENT_NAMES:
        raw_path = raw_components[name]
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise InvalidProviderConfigError(
                f"commute_fraunhofer config key 'components.{name}' must be a "
                "non-empty string."
            )
        stripped = raw_path.strip()
        path = Path(stripped)
        if path.is_absolute() or ".." in path.parts:
            raise InvalidProviderConfigError(
                f"commute_fraunhofer config key 'components.{name}' must be a "
                "relative path under model_dir without '..' segments."
            )
        paths[name] = stripped
    return paths


def _parse_config_syntax(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise InvalidProviderConfigError("commute_fraunhofer config must be a JSON object.")
    unknown = sorted(set(config) - _ALLOWED_CONFIG_KEYS)
    if unknown:
        raise InvalidProviderConfigError(
            "commute_fraunhofer does not support config key(s): "
            f"{', '.join(unknown)}."
        )
    missing = [key for key in _REQUIRED_CONFIG_KEYS if key not in config]
    if missing:
        raise InvalidProviderConfigError(
            "commute_fraunhofer config is missing required key(s): "
            f"{', '.join(missing)}."
        )

    feature_set = config["feature_set"]
    if not isinstance(feature_set, str) or not feature_set.strip():
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'feature_set' must be a non-empty string."
        )
    feature_set = feature_set.strip()
    if feature_set not in _FEATURE_SET_PATHS:
        available = ", ".join(sorted(_FEATURE_SET_PATHS))
        raise InvalidProviderConfigError(
            f"commute_fraunhofer config key 'feature_set' must be one of: {available}."
        )

    estimand = config["estimand"]
    if estimand != SUPPORTED_ESTIMAND:
        raise InvalidProviderConfigError(
            f"commute_fraunhofer config key 'estimand' must be '{SUPPORTED_ESTIMAND}'."
        )

    cause = config["cause"]
    if isinstance(cause, bool) or not isinstance(cause, int) or cause < 1:
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'cause' must be a positive integer."
        )

    horizon_raw = config["horizon"]
    if isinstance(horizon_raw, bool) or not isinstance(horizon_raw, (int, float)):
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'horizon' must be numeric."
        )
    horizon = float(horizon_raw)
    if not math.isfinite(horizon) or horizon <= 0:
        raise InvalidProviderConfigError(
            "commute_fraunhofer config key 'horizon' must be a positive finite number."
        )

    return {
        "feature_set": feature_set,
        "estimand": estimand,
        "cause": cause,
        "horizon": horizon,
        "model_dir": _relative_config_text(config, "model_dir"),
        "model_env_dir": _relative_config_text(config, "model_env_dir"),
        "components": _component_rel_paths(config),
    }


def _resolve_config(
    config: dict[str, Any],
    *,
    route_id: str | None,
) -> _ResolvedFraunhoferConfig:
    parsed = _parse_config_syntax(config)
    prefix = f"Route '{route_id}' " if route_id else "commute_fraunhofer "

    raw_models_dir = get_backend_settings().models_dir
    if not isinstance(raw_models_dir, str) or not raw_models_dir.strip():
        raise InvalidProviderConfigError(
            "Backend setting 'models_dir' must be a non-empty string."
        )
    models_dir = Path(raw_models_dir).expanduser().resolve()

    model_dir = _resolve_under(models_dir, parsed["model_dir"], "model_dir")
    if not model_dir.is_dir():
        raise ComponentLoadError(
            f"{prefix}model_dir does not exist under models_dir: {parsed['model_dir']}.",
            route_id=route_id,
        )

    model_env_dir = _resolve_under(
        models_dir, parsed["model_env_dir"], "model_env_dir"
    )
    if not model_env_dir.is_dir():
        raise ComponentLoadError(
            f"{prefix}model environment directory does not exist under models_dir: "
            f"{parsed['model_env_dir']}.",
            route_id=route_id,
        )
    python_executable = model_env_dir / ".venv" / "bin" / "python"
    if not python_executable.is_file() or not os.access(python_executable, os.X_OK):
        raise ComponentLoadError(
            f"{prefix}model environment Python is missing or not executable: "
            f"{parsed['model_env_dir']}/.venv/bin/python.",
            route_id=route_id,
        )

    if not _WORKER_SCRIPT_PATH.is_file():
        raise ComponentLoadError(
            f"{prefix}worker script does not exist: {_WORKER_SCRIPT_PATH}.",
            route_id=route_id,
        )

    component_paths: dict[str, Path] = {}
    for name in COMPONENT_NAMES:
        relative_path = parsed["components"][name]
        resolved_path = _resolve_under(
            model_dir, relative_path, f"components.{name}"
        )
        if not resolved_path.is_file():
            raise ComponentLoadError(
                f"{prefix}component '{name}' artifact does not exist: {relative_path}.",
                route_id=route_id,
                component_id=name,
            )
        component_paths[name] = resolved_path

    hte_dir = component_paths["hte_learner"].parent
    for metadata_name in REQUIRED_METADATA_FILES:
        metadata_path = hte_dir / metadata_name
        if not metadata_path.is_file():
            raise ComponentLoadError(
                f"{prefix}metadata file does not exist: "
                f"{parsed['components']['hte_learner']} ({metadata_name}).",
                route_id=route_id,
                component_id="hte_learner",
            )
        try:
            metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ComponentLoadError(
                f"{prefix}unable to read metadata file {metadata_name}: {exc}",
                route_id=route_id,
                component_id="hte_learner",
            ) from exc
        except json.JSONDecodeError as exc:
            raise ComponentLoadError(
                f"{prefix}invalid JSON in metadata file {metadata_name}: {exc}",
                route_id=route_id,
                component_id="hte_learner",
            ) from exc
        if not isinstance(metadata_payload, dict):
            raise ComponentLoadError(
                f"{prefix}metadata file {metadata_name} must contain a JSON object.",
                route_id=route_id,
                component_id="hte_learner",
            )

    feature_set = parsed["feature_set"]
    load_route_feature_set(feature_set)

    return _ResolvedFraunhoferConfig(
        feature_set=feature_set,
        estimand=parsed["estimand"],
        cause=parsed["cause"],
        horizon=parsed["horizon"],
        model_dir=model_dir,
        model_env_dir=model_env_dir,
        python_executable=python_executable,
        worker_script=_WORKER_SCRIPT_PATH,
        component_paths=component_paths,
        component_rel_paths=dict(parsed["components"]),
        model_dir_label=parsed["model_dir"],
        model_env_dir_label=parsed["model_env_dir"],
    )


class CommuteFraunhoferProvider:
    provider_id = PROVIDER_ID

    def validate_config(self, config: dict[str, Any]) -> None:
        _resolve_config(config, route_id=None)

    def build(self, route_config: RouteConfig) -> PredictionRoute:
        resolved = _resolve_config(route_config.config, route_id=route_config.id)
        features = load_route_feature_set(resolved.feature_set)
        return CommuteFraunhoferRoute(route_config, features, resolved)


class CommuteFraunhoferRoute:
    def __init__(
        self,
        route_config: RouteConfig,
        features: list[FeatureSchema],
        resolved: _ResolvedFraunhoferConfig,
    ) -> None:
        self._route_config = route_config
        self._features = list(features)
        self._feature_by_id = {feature.id: feature for feature in self._features}
        self._resolved = resolved
        self._descriptor: RouteDescriptor | None = None
        self._lock = Lock()

    def _metadata(self) -> dict[str, Any]:
        return {
            "validated": False,
            "model_family": "causurv_tlearner",
            "estimand": self._resolved.estimand,
            "cause": self._resolved.cause,
            "horizon": self._resolved.horizon,
            "time_unit": "days",
            "prediction_type": "cif_1",
            "ite_type": "diff",
            "feature_set": self._resolved.feature_set,
            "model_dir": self._resolved.model_dir_label,
            "model_environment": "isolated_subprocess",
            "artifacts": dict(self._resolved.component_rel_paths),
            "imputer": {
                "used": False,
                "reason": (
                    "Training outcome columns endpoint/time_to_endpoint are "
                    "training-only and are never supplied as route inputs."
                ),
            },
        }

    @property
    def descriptor(self) -> RouteDescriptor:
        with self._lock:
            if self._descriptor is None:
                self._descriptor = RouteDescriptor(
                    id=self._route_config.id,
                    label=self._route_config.label,
                    description=self._route_config.description,
                    features=list(self._features),
                    outputs=[
                        OutputDescriptor(type="ite", id="ite", label=ITE_LABEL),
                        OutputDescriptor(type="shap", id="shap", label=SHAP_LABEL),
                        OutputDescriptor(
                            type="anomaly", id="anomaly", label=ANOMALY_LABEL
                        ),
                    ],
                    disclaimer=DISCLAIMER,
                    model_metadata=self._metadata(),
                )
            return self._descriptor

    def model_metadata(self) -> dict[str, Any]:
        return self._metadata()

    # ------------------------------------------------------------------
    # Prediction
    # ------------------------------------------------------------------
    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        request = self._build_worker_request(values)
        response = self._run_worker(request)
        return self._outputs(values, response)

    def _build_worker_request(self, values: dict[str, Any]) -> dict[str, Any]:
        features = {feature.id: values[feature.id] for feature in self._features}
        return {
            "model_dir": str(self._resolved.model_dir),
            "components": {
                name: str(self._resolved.component_paths[name])
                for name in COMPONENT_NAMES
            },
            "estimand": self._resolved.estimand,
            "cause": self._resolved.cause,
            "horizon": self._resolved.horizon,
            "features": features,
        }

    def _run_worker(self, request: dict[str, Any]) -> dict[str, Any]:
        env = dict(os.environ)
        for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(key, None)
        env["PYTHONIOENCODING"] = "utf-8"
        command = [
            str(self._resolved.python_executable),
            str(self._resolved.worker_script),
        ]
        try:
            completed = subprocess.run(
                command,
                input=json.dumps(request),
                text=True,
                capture_output=True,
                timeout=WORKER_TIMEOUT_SECONDS,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CommuteFraunhoferWorkerError(
                "COMMUTE Fraunhofer worker timed out after "
                f"{WORKER_TIMEOUT_SECONDS:g} seconds."
            ) from exc
        except OSError as exc:
            raise CommuteFraunhoferWorkerError(
                f"Unable to start COMMUTE Fraunhofer worker: {exc}"
            ) from exc

        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            stdout = (completed.stdout or "").strip()
            detail = stderr or stdout or f"exit code {completed.returncode}"
            if len(detail) > 2000:
                detail = detail[-2000:]
            raise CommuteFraunhoferWorkerError(
                "COMMUTE Fraunhofer worker failed with exit code "
                f"{completed.returncode}: {detail}"
            )

        try:
            response = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise RouteOutputError(
                f"COMMUTE Fraunhofer worker returned invalid JSON: {exc}"
            ) from exc
        if not isinstance(response, dict):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker must return a JSON object."
            )
        return response

    def _outputs(
        self,
        values: dict[str, Any],
        response: dict[str, Any],
    ) -> list[OutputBlock]:
        ite_payload = _require_mapping(response.get("ite"), "ite")
        estimate = _require_finite(ite_payload.get("estimate"), "ite estimate")
        times = _require_finite_list(ite_payload.get("time"), "ite time")
        differences = _require_finite_list(
            ite_payload.get("difference"), "ite difference"
        )
        if len(times) != 1 or len(differences) != 1:
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker must return exactly one ITE value "
                "for the configured horizon."
            )
        if not math.isclose(
            times[0], self._resolved.horizon, rel_tol=1e-6, abs_tol=1e-6
        ):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker returned an ITE time that does not "
                "match the configured horizon."
            )
        returned_estimand = ite_payload.get("estimand")
        if returned_estimand is not None and returned_estimand != self._resolved.estimand:
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker returned an unexpected estimand."
            )
        returned_cause = ite_payload.get("cause")
        if returned_cause is not None and returned_cause != self._resolved.cause:
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker returned an unexpected cause."
            )

        shap_payload = _require_mapping(response.get("shap"), "shap")
        shap_columns = _require_string_list(
            shap_payload.get("columns"), "shap columns"
        )
        shap_values = _require_finite_list(
            shap_payload.get("values"), "shap values"
        )
        if len(shap_columns) != len(shap_values):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker returned mismatched SHAP columns and values."
            )
        if len(set(shap_columns)) != len(shap_columns):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker returned duplicate SHAP columns."
            )
        contributions_raw = shap_payload.get("feature_contributions")
        if not isinstance(contributions_raw, list):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker SHAP output must include "
                "'feature_contributions' list."
            )
        contributions: dict[str, float] = {}
        for entry in contributions_raw:
            if not isinstance(entry, dict):
                raise RouteOutputError(
                    "COMMUTE Fraunhofer worker SHAP contribution entries must be objects."
                )
            feature_id = entry.get("feature_id")
            if not isinstance(feature_id, str) or feature_id not in self._feature_by_id:
                raise RouteOutputError(
                    f"COMMUTE Fraunhofer worker returned unknown SHAP feature "
                    f"id '{feature_id}'."
                )
            if feature_id in contributions:
                raise RouteOutputError(
                    f"COMMUTE Fraunhofer worker returned duplicate SHAP feature "
                    f"id '{feature_id}'."
                )
            contributions[feature_id] = _require_finite(
                entry.get("shap_value"),
                f"SHAP value for '{feature_id}'",
            )
        missing_features = [
            feature.id
            for feature in self._features
            if feature.id not in contributions
        ]
        if missing_features:
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker omitted SHAP contributions for: "
                f"{', '.join(missing_features)}."
            )

        anomaly = response.get("anomaly")
        if not isinstance(anomaly, bool):
            raise RouteOutputError(
                "COMMUTE Fraunhofer worker anomaly output must be a boolean."
            )

        imputer_metadata = _imputer_metadata(response.get("imputer"))

        shap_entries: list[dict[str, Any]] = []
        for feature in self._features:
            contribution = contributions[feature.id]
            shap_entries.append(
                {
                    "feature_id": feature.id,
                    "feature_label": feature.label,
                    "category": feature.category,
                    "selected_value": values[feature.id],
                    "selected_value_label": _format_feature_value(
                        feature, values[feature.id]
                    ),
                    "shap_value": _round(contribution),
                    "abs_shap_value": _round(abs(contribution)),
                    "direction": (
                        "raises"
                        if contribution > 0
                        else "lowers" if contribution < 0 else "neutral"
                    ),
                }
            )
        shap_entries.sort(key=lambda entry: entry["abs_shap_value"], reverse=True)

        ite_metadata = {
            "estimand": self._resolved.estimand,
            "cause": self._resolved.cause,
            "horizon": self._resolved.horizon,
            "time_unit": "days",
            "prediction_type": "cif_1",
            "ite_type": "diff",
            "model_environment": "isolated_subprocess",
        }
        if imputer_metadata is not None:
            ite_metadata["imputer"] = imputer_metadata

        return [
            OutputBlock(
                type="ite",
                id="ite",
                label=ITE_LABEL,
                value={
                    "estimate": _round(estimate),
                    "time": [_round(time_value) for time_value in times],
                    "difference": [
                        _round(difference) for difference in differences
                    ],
                    "estimand": self._resolved.estimand,
                    "cause": self._resolved.cause,
                    "horizon": _round(self._resolved.horizon),
                },
                metadata=ite_metadata,
            ),
            OutputBlock(
                type="shap",
                id="shap",
                label=SHAP_LABEL,
                value=shap_entries,
                metadata={
                    "basis": "model_shap",
                    "basis_description": (
                        "SHAP contributions from the model's TreeExplainer for "
                        "this profile."
                    ),
                    "aggregation": (
                        "One-hot encoded child columns are summed back to the "
                        "raw route feature where applicable."
                    ),
                    "direction_note": (
                        "direction=raises means the feature increases the model "
                        "output; direction=lowers means it decreases it."
                    ),
                    "sorted_by": "abs_shap_value",
                    "explainer_feature_count": len(shap_columns),
                    "aggregated_feature_count": len(shap_entries),
                },
            ),
            OutputBlock(
                type="anomaly",
                id="anomaly",
                label=ANOMALY_LABEL,
                value=anomaly,
                metadata={
                    "question": "Is this profile unusual for the model population?",
                    "answer": "yes" if anomaly else "no",
                    "detector": "IsolationForest",
                    "prediction_code": -1 if anomaly else 1,
                    "rule": "IsolationForest.predict == -1",
                },
            ),
        ]


def _imputer_metadata(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise RouteOutputError(
            "COMMUTE Fraunhofer worker 'imputer' metadata must be an object."
        )
    if raw.get("used") is True:
        raise RouteOutputError(
            "COMMUTE Fraunhofer worker must not invoke the training imputer."
        )
    metadata: dict[str, Any] = {
        "loaded": bool(raw.get("loaded", True)),
        "used": False,
    }
    training_outcome_columns = raw.get("training_outcome_columns")
    if isinstance(training_outcome_columns, list):
        metadata["training_outcome_columns"] = [
            str(column) for column in training_outcome_columns
        ]
    return metadata


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RouteOutputError(
            f"COMMUTE Fraunhofer worker '{label}' output must be an object."
        )
    return value


def _require_finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RouteOutputError(
            f"COMMUTE Fraunhofer worker {label} must be a number."
        )
    number = float(value)
    if not math.isfinite(number):
        raise RouteOutputError(
            f"COMMUTE Fraunhofer worker {label} must be finite."
        )
    return number


def _require_finite_list(value: Any, label: str) -> list[float]:
    if not isinstance(value, list):
        raise RouteOutputError(
            f"COMMUTE Fraunhofer worker {label} must be a list of numbers."
        )
    return [
        _require_finite(item, f"{label}[{index}]")
        for index, item in enumerate(value)
    ]


def _require_string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise RouteOutputError(
            f"COMMUTE Fraunhofer worker {label} must be a list of strings."
        )
    return list(value)


def _format_feature_value(feature: FeatureSchema, value: Any) -> str:
    if feature.dtype == "categorical":
        for option in feature.options or []:
            if option.value == value:
                return option.label
    if feature.unit:
        return f"{value} {feature.unit}"
    return str(value)


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)
