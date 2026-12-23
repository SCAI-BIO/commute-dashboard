"""Provider for the file-backed PREDICTOM prediction route.

The backend process never imports joblib, hazardous, xgboost, pandas, or the
model environment's scikit-learn/SHAP packages. The provider validates trusted
operator-supplied paths under ``settings.models_dir`` and invokes the standalone
worker with the model environment's Python interpreter. Only JSON crosses the
process boundary.
"""

from __future__ import annotations

import csv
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
    PredictionRoute,
    RouteDescriptor,
    RouteOutputError,
)
from .components import ComponentLoadError
from .config import RouteConfig
from .features import FeatureSchema, validate_feature_schemas


logger = logging.getLogger("commute.api")

PROVIDER_ID = "predictom"
DEFAULT_FEATURE_SET = "predictom"
WORKER_TIMEOUT_SECONDS = 60.0

_FEATURE_SET_PATHS: dict[str, Path] = {
    "predictom": Path(__file__).resolve().parents[1]
    / "defaults"
    / "predictom_feature_definitions.json",
}
_WORKER_SCRIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "predictom_worker.py"
)

COMPONENT_NAMES = (
    "model",
    "scaler",
    "shap_surrogate",
    "absolute_risk_thresholds",
    "age_norm_cif",
    "cif_percentiles_by_age",
)
EXPECTED_CSV_HEADERS: dict[str, set[str]] = {
    "absolute_risk_thresholds": {"horizon", "p70", "p90", "n"},
    "age_norm_cif": {"horizon", "age_mid", "n", "n_events", "cif", "lo", "hi"},
    "cif_percentiles_by_age": {"age_mid", "percentile", "cif", "n"},
}
REQUIRED_CONFIG_KEYS = {
    "feature_set",
    "model_dir",
    "model_env_dir",
    "components",
    "horizon_years",
    "risk_event",
}
ALLOWED_CONFIG_KEYS = set(REQUIRED_CONFIG_KEYS)
SUPPORTED_EVENTS = {"no_event", "event_1", "event_2"}

DISCLAIMER = (
    "PREDICTOM prediction route. Estimates are model-based and not validated "
    "clinical predictions. Do not use for diagnosis, prognosis, or treatment "
    "decisions."
)


@dataclass(frozen=True)
class ResolvedPredictomConfig:
    feature_set: str
    horizon_years: float
    risk_event: str
    model_dir: Path
    model_env_dir: Path
    python_executable: Path
    worker_script: Path
    component_paths: dict[str, Path]
    component_rel_paths: dict[str, str]
    model_dir_label: str
    model_env_dir_label: str


def _prefix(route_id: str | None) -> str:
    return f"Route '{route_id}' " if route_id else "predictom "


def _relative_config_text(
    config: dict[str, Any],
    key: str,
    *,
    route_id: str | None,
) -> str:
    value = config.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key '{key}' must be a non-empty string."
        )
    stripped = value.strip()
    path = Path(stripped)
    if path.is_absolute() or ".." in path.parts:
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key '{key}' must be a relative path "
            "under models_dir without '..' segments."
        )
    return stripped


def _component_rel_paths(
    config: dict[str, Any],
    *,
    route_id: str | None,
) -> dict[str, str]:
    raw_components = config.get("components")
    if not isinstance(raw_components, dict):
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'components' must be an object "
            f"mapping {', '.join(COMPONENT_NAMES)} to relative artifact paths."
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
            f"{_prefix(route_id)}config key 'components' is invalid: "
            f"{'; '.join(details)}."
        )

    paths: dict[str, str] = {}
    for name in COMPONENT_NAMES:
        raw_path = raw_components[name]
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise InvalidProviderConfigError(
                f"{_prefix(route_id)}config key 'components.{name}' must be "
                "a non-empty string."
            )
        stripped = raw_path.strip()
        path = Path(stripped)
        if path.is_absolute() or ".." in path.parts:
            raise InvalidProviderConfigError(
                f"{_prefix(route_id)}config key 'components.{name}' must be "
                "a relative path under model_dir without '..' segments."
            )
        paths[name] = stripped
    return paths


def _parse_config_syntax(
    config: dict[str, Any],
    *,
    route_id: str | None,
) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config must be a JSON object."
        )
    unknown = sorted(set(config) - ALLOWED_CONFIG_KEYS)
    if unknown:
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}does not support config key(s): "
            f"{', '.join(unknown)}."
        )
    missing = [key for key in REQUIRED_CONFIG_KEYS if key not in config]
    if missing:
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config is missing required key(s): "
            f"{', '.join(missing)}."
        )

    feature_set = config["feature_set"]
    if not isinstance(feature_set, str) or not feature_set.strip():
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'feature_set' must be a non-empty string."
        )
    feature_set = feature_set.strip()
    if feature_set not in _FEATURE_SET_PATHS:
        available = ", ".join(sorted(_FEATURE_SET_PATHS))
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'feature_set' must be one of: {available}."
        )

    horizon_raw = config["horizon_years"]
    if isinstance(horizon_raw, bool) or not isinstance(horizon_raw, (int, float)):
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'horizon_years' must be numeric."
        )
    horizon_years = float(horizon_raw)
    if not math.isfinite(horizon_years) or horizon_years <= 0:
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'horizon_years' must be a positive "
            "finite number."
        )

    risk_event = config["risk_event"]
    if not isinstance(risk_event, str) or not risk_event.strip():
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'risk_event' must be a non-empty string."
        )
    risk_event = risk_event.strip()
    if risk_event not in SUPPORTED_EVENTS:
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}config key 'risk_event' must be one of: "
            f"{', '.join(sorted(SUPPORTED_EVENTS))}."
        )

    return {
        "feature_set": feature_set,
        "horizon_years": horizon_years,
        "risk_event": risk_event,
        "model_dir": _relative_config_text(config, "model_dir", route_id=route_id),
        "model_env_dir": _relative_config_text(
            config, "model_env_dir", route_id=route_id
        ),
        "components": _component_rel_paths(config, route_id=route_id),
    }


def _resolve_under(
    root: Path,
    relative: str,
    label: str,
    *,
    route_id: str | None,
) -> Path:
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise InvalidProviderConfigError(
            f"{_prefix(route_id)}{label} must resolve inside models_dir."
        )
    return candidate


def _validate_csv_header(
    path: Path,
    expected_header: set[str],
    label: str,
    *,
    route_id: str | None,
) -> None:
    if not path.is_file():
        raise ComponentLoadError(
            f"{_prefix(route_id)}normative CSV is missing: {label} ({path}).",
            route_id=route_id,
            component_id=label,
        )
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            header_row = next(csv.reader(handle), None)
    except OSError as exc:
        raise ComponentLoadError(
            f"{_prefix(route_id)}unable to read normative CSV {label}: {exc}",
            route_id=route_id,
            component_id=label,
        ) from exc
    if not header_row:
        raise ComponentLoadError(
            f"{_prefix(route_id)}normative CSV {label} is empty or has no header.",
            route_id=route_id,
            component_id=label,
        )
    actual_header = {column.strip() for column in header_row}
    missing = sorted(expected_header - actual_header)
    if missing:
        raise ComponentLoadError(
            f"{_prefix(route_id)}normative CSV {label} is missing column(s): "
            f"{', '.join(missing)}.",
            route_id=route_id,
            component_id=label,
        )


def _resolve_predictom_config(
    config: dict[str, Any],
    *,
    route_id: str | None,
) -> ResolvedPredictomConfig:
    parsed = _parse_config_syntax(config, route_id=route_id)

    raw_models_dir = get_backend_settings().models_dir
    if not isinstance(raw_models_dir, str) or not raw_models_dir.strip():
        raise InvalidProviderConfigError(
            "Backend setting 'models_dir' must be a non-empty string."
        )
    models_dir = Path(raw_models_dir).expanduser().resolve()
    if not models_dir.is_dir():
        raise ComponentLoadError(
            f"{_prefix(route_id)}models_dir does not exist: {models_dir}.",
            route_id=route_id,
        )

    model_dir = _resolve_under(
        models_dir,
        parsed["model_dir"],
        "model_dir",
        route_id=route_id,
    )
    if not model_dir.is_dir():
        raise ComponentLoadError(
            f"{_prefix(route_id)}model_dir does not exist under models_dir: "
            f"{parsed['model_dir']}.",
            route_id=route_id,
        )

    model_env_dir = _resolve_under(
        models_dir,
        parsed["model_env_dir"],
        "model_env_dir",
        route_id=route_id,
    )
    if not model_env_dir.is_dir():
        raise ComponentLoadError(
            f"{_prefix(route_id)}model environment directory does not exist "
            f"under models_dir: {parsed['model_env_dir']}.",
            route_id=route_id,
        )

    python_executable = model_env_dir / ".venv" / "bin" / "python"
    if not python_executable.is_file() or not os.access(python_executable, os.X_OK):
        raise ComponentLoadError(
            f"{_prefix(route_id)}model environment Python is missing or not "
            f"executable: {parsed['model_env_dir']}/.venv/bin/python.",
            route_id=route_id,
        )

    if not _WORKER_SCRIPT_PATH.is_file():
        raise ComponentLoadError(
            f"{_prefix(route_id)}worker script does not exist: "
            f"{_WORKER_SCRIPT_PATH}.",
            route_id=route_id,
        )

    feature_path = _FEATURE_SET_PATHS[parsed["feature_set"]]
    if not feature_path.is_file():
        raise ComponentLoadError(
            f"{_prefix(route_id)}route feature set file does not exist: "
            f"{feature_path}.",
            route_id=route_id,
        )

    component_paths: dict[str, Path] = {}
    for name in COMPONENT_NAMES:
        relative_path = parsed["components"][name]
        resolved_path = _resolve_under(
            model_dir,
            relative_path,
            f"components.{name}",
            route_id=route_id,
        )
        if not resolved_path.is_file():
            raise ComponentLoadError(
                f"{_prefix(route_id)}component '{name}' artifact does not "
                f"exist: {relative_path}.",
                route_id=route_id,
                component_id=name,
            )
        component_paths[name] = resolved_path

    for name, expected_header in EXPECTED_CSV_HEADERS.items():
        _validate_csv_header(
            component_paths[name],
            expected_header,
            name,
            route_id=route_id,
        )

    # Validate the route-scoped feature file during startup validation as well.
    load_predictom_feature_set(parsed["feature_set"])

    return ResolvedPredictomConfig(
        feature_set=parsed["feature_set"],
        horizon_years=parsed["horizon_years"],
        risk_event=parsed["risk_event"],
        model_dir=model_dir,
        model_env_dir=model_env_dir,
        python_executable=python_executable,
        worker_script=_WORKER_SCRIPT_PATH,
        component_paths=component_paths,
        component_rel_paths=dict(parsed["components"]),
        model_dir_label=parsed["model_dir"],
        model_env_dir_label=parsed["model_env_dir"],
    )


def load_predictom_feature_set(feature_set_id: str) -> list[FeatureSchema]:
    """Load and validate the route's feature definitions."""

    try:
        path = _FEATURE_SET_PATHS[feature_set_id]
    except KeyError as exc:
        available = ", ".join(sorted(_FEATURE_SET_PATHS))
        raise InvalidProviderConfigError(
            f"Unknown predictom feature set '{feature_set_id}'. "
            f"Available feature sets: {available}."
        ) from exc

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidProviderConfigError(
            f"Unable to read predictom feature set '{feature_set_id}' from "
            f"{path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise InvalidProviderConfigError(
            f"Invalid JSON in predictom feature set '{feature_set_id}' "
            f"({path}): {exc}"
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise InvalidProviderConfigError(
            f"Predictom feature set '{feature_set_id}' must be an object with "
            "a 'features' list."
        )
    if not payload["features"]:
        raise InvalidProviderConfigError(
            f"Predictom feature set '{feature_set_id}' must declare at least "
            "one feature."
        )

    try:
        features = [FeatureSchema.model_validate(item) for item in payload["features"]]
        validate_feature_schemas(features)
    except (ValidationError, ValueError) as exc:
        raise InvalidProviderConfigError(
            f"Invalid feature schema in predictom feature set "
            f"'{feature_set_id}': {exc}"
        ) from exc
    return features


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RouteOutputError(
            f"PREDICTOM worker '{label}' output must be an object."
        )
    return value


def _require_finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RouteOutputError(
            f"PREDICTOM worker {label} must be a number."
        )
    number = float(value)
    if not math.isfinite(number):
        raise RouteOutputError(
            f"PREDICTOM worker {label} must be finite."
        )
    return number


def _format_feature_value(feature: FeatureSchema, value: Any) -> str:
    if feature.dtype == "categorical":
        for option in feature.options or []:
            if option.value == value:
                return option.label
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


class PredictomProvider:
    provider_id = PROVIDER_ID

    def validate_config(self, config: dict[str, Any]) -> None:
        _resolve_predictom_config(config, route_id=None)

    def build(self, route_config: RouteConfig) -> PredictionRoute:
        resolved = _resolve_predictom_config(
            route_config.config,
            route_id=route_config.id,
        )
        features = load_predictom_feature_set(resolved.feature_set)
        return PredictomRoute(route_config, features, resolved)


class PredictomRoute:
    def __init__(
        self,
        route_config: RouteConfig,
        features: list[FeatureSchema],
        resolved: ResolvedPredictomConfig,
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
            "model_family": "hazardous_survival_boost",
            "event": self._resolved.risk_event,
            "horizon_years": self._resolved.horizon_years,
            "time_unit": "days",
            "model_dir": self._resolved.model_dir_label,
            "model_environment": "isolated_subprocess",
            "artifacts": dict(self._resolved.component_rel_paths),
            "shap_surrogate": {
                "kind": "xgboost_surrogate",
                "basis": "surrogate_explains_event_1_risk",
                "note": "SHAP values are surrogate approximations, not exact SurvivalBoost SHAP values.",
            },
            "normative": {
                "method": "implementer_defined",
                "files": [
                    "absolute_risk_thresholds",
                    "age_norm_cif",
                    "cif_percentiles_by_age",
                ],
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
                        OutputDescriptor(
                            type="regression",
                            id="risk_10y",
                            label="10-year PREDICTOM risk (event_1)",
                        ),
                        OutputDescriptor(
                            type="shap",
                            id="shap",
                            label="Surrogate SHAP contributions",
                        ),
                        OutputDescriptor(
                            type="json",
                            id="normative",
                            label="Normative reference comparison",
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
        return {
            "model_dir": str(self._resolved.model_dir),
            "components": {
                name: str(self._resolved.component_paths[name])
                for name in COMPONENT_NAMES
            },
            "horizon_years": self._resolved.horizon_years,
            "risk_event": self._resolved.risk_event,
            "features": {
                feature.id: values[feature.id] for feature in self._features
            },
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
            raise RouteOutputError(
                "PREDICTOM worker timed out after "
                f"{WORKER_TIMEOUT_SECONDS:g} seconds."
            ) from exc
        except OSError as exc:
            raise RouteOutputError(
                f"Unable to start PREDICTOM worker: {exc}"
            ) from exc

        if completed.returncode != 0:
            detail = (completed.stderr or "").strip() or (completed.stdout or "").strip()
            if len(detail) > 2000:
                detail = detail[-2000:]
            raise RouteOutputError(
                "PREDICTOM worker failed with exit code "
                f"{completed.returncode}: {detail or 'no error output'}"
            )

        try:
            response = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise RouteOutputError(
                f"PREDICTOM worker returned invalid JSON: {exc}"
            ) from exc
        if not isinstance(response, dict):
            raise RouteOutputError(
                "PREDICTOM worker must return a JSON object."
            )
        return response

    def _outputs(
        self,
        values: dict[str, Any],
        response: dict[str, Any],
    ) -> list[OutputBlock]:
        risk_payload = _require_mapping(response.get("risk"), "risk")
        risk_value = _require_finite(risk_payload.get("value"), "risk value")
        if not 0.0 <= risk_value <= 1.0:
            raise RouteOutputError(
                "PREDICTOM worker risk value must be between 0 and 1."
            )

        returned_event = risk_payload.get("event", self._resolved.risk_event)
        if returned_event != self._resolved.risk_event:
            raise RouteOutputError(
                "PREDICTOM worker returned an unexpected risk event: "
                f"{returned_event!r}."
            )
        returned_horizon = _require_finite(
            risk_payload.get("horizon_years", self._resolved.horizon_years),
            "risk horizon_years",
        )
        if not math.isclose(
            returned_horizon,
            self._resolved.horizon_years,
            rel_tol=1e-6,
            abs_tol=1e-6,
        ):
            raise RouteOutputError(
                "PREDICTOM worker returned a risk horizon that does not match "
                "the configured horizon."
            )

        risk_metadata: dict[str, Any] = {}
        if "horizon_days" in risk_payload:
            risk_metadata["horizon_days"] = _require_finite(
                risk_payload["horizon_days"], "risk horizon_days"
            )

        shap_payload = _require_mapping(response.get("shap"), "shap")
        contributions = self._shap_contributions(shap_payload)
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
                    "shap_value": contribution,
                    "abs_shap_value": abs(contribution),
                    "direction": (
                        "raises"
                        if contribution > 0
                        else "lowers"
                        if contribution < 0
                        else "neutral"
                    ),
                }
            )
        shap_entries.sort(key=lambda entry: entry["abs_shap_value"], reverse=True)

        if "normative" not in response:
            raise RouteOutputError(
                "PREDICTOM worker omitted the normative output."
            )
        normative_value = response["normative"]
        try:
            json.dumps(normative_value, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise RouteOutputError(
                f"PREDICTOM worker normative output is not valid JSON: {exc}"
            ) from exc

        return [
            OutputBlock(
                type="regression",
                id="risk_10y",
                label="10-year PREDICTOM risk (event_1)",
                value={
                    "value": risk_value,
                    "unit": "probability",
                    "event": returned_event,
                    "horizon_years": returned_horizon,
                },
                metadata=risk_metadata,
            ),
            OutputBlock(
                type="shap",
                id="shap",
                label="Surrogate SHAP contributions",
                value=shap_entries,
            ),
            OutputBlock(
                type="json",
                id="normative",
                label="Normative reference comparison",
                value=normative_value,
            ),
        ]

    def _shap_contributions(
        self,
        payload: dict[str, Any],
    ) -> dict[str, float]:
        contributions: dict[str, float] = {}

        raw_entries = payload.get("feature_contributions")
        if raw_entries is not None:
            if not isinstance(raw_entries, list):
                raise RouteOutputError(
                    "PREDICTOM worker shap.feature_contributions must be a list."
                )
            for entry in raw_entries:
                if not isinstance(entry, dict):
                    raise RouteOutputError(
                        "PREDICTOM worker SHAP contribution entries must be objects."
                    )
                feature_id = entry.get("feature_id")
                if not isinstance(feature_id, str) or feature_id not in self._feature_by_id:
                    raise RouteOutputError(
                        f"PREDICTOM worker returned unknown SHAP feature id {feature_id!r}."
                    )
                if feature_id in contributions:
                    raise RouteOutputError(
                        f"PREDICTOM worker returned duplicate SHAP feature id '{feature_id}'."
                    )
                contributions[feature_id] = _require_finite(
                    entry.get("shap_value"),
                    f"SHAP value for '{feature_id}'",
                )
        else:
            columns = payload.get("columns")
            values = payload.get("values")
            if not isinstance(columns, list) or not isinstance(values, list):
                raise RouteOutputError(
                    "PREDICTOM worker SHAP output must include "
                    "feature_contributions, or matching columns and values."
                )
            if len(columns) != len(values):
                raise RouteOutputError(
                    "PREDICTOM worker returned mismatched SHAP columns and values."
                )
            if len(set(columns)) != len(columns):
                raise RouteOutputError(
                    "PREDICTOM worker returned duplicate SHAP columns."
                )
            for column, value in zip(columns, values):
                if not isinstance(column, str) or column not in self._feature_by_id:
                    raise RouteOutputError(
                        f"PREDICTOM worker returned unknown SHAP feature id {column!r}. "
                        "Aggregate model-column SHAP values to route feature ids "
                        "in the worker."
                    )
                contributions[column] = _require_finite(
                    value, f"SHAP value for '{column}'"
                )

        missing = [
            feature.id
            for feature in self._features
            if feature.id not in contributions
        ]
        if missing:
            raise RouteOutputError(
                "PREDICTOM worker omitted SHAP contributions for: "
                f"{', '.join(missing)}."
            )
        return contributions