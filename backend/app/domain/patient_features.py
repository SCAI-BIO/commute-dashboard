"""Canonical patient feature catalog and patient-feature value validation.

The catalog is the single source of truth for patient data that may be stored
on a patient record or used to resolve a prediction route's model-facing
features. It intentionally excludes treatment-plan fields (medications and
adherence): treatment plans are legacy-only and are never an input source for
COMMUTE patient-centric routes.

Feature ids are stable. A route may use a different id for the same concept and
declare an alias mapping in its patient-input mapping; the bridge resolves both
to the same canonical patient value.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..utils.datetime import age_on_date


PatientFeatureDType = Literal["numeric", "categorical", "date", "string"]
PatientFeatureStorage = Literal["clinical_feature", "demographic", "derived"]
PatientFeatureTransform = Literal["age"]

_BUILTIN_CATALOG_PATH = Path(__file__).resolve().parents[1] / "defaults" / "patient_feature_catalog.json"

# Characters used by the legacy clinical validation messages. The API keeps
# returning these messages so existing patient-create clients and tests do not
# break when the catalog becomes the source of truth.
_LEGACY_CATEGORY = "clinical"


class PatientFeatureValidationError(ValueError):
    """Raised when a patient feature value is unknown, mistyped, or out of range."""


class PatientFeatureOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    value: Any

    @field_validator("label")
    @classmethod
    def _strip_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty.")
        return stripped


class PatientFeatureDefinition(BaseModel):
    """One canonical patient feature.

    ``storage`` describes where the value lives: a clinical feature JSON value,
    a demographic column on the patient record, or a value derived on demand
    (currently only age from date_of_birth).
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    dtype: PatientFeatureDType
    storage: PatientFeatureStorage
    category: str = Field(min_length=1)
    default: Any = None
    default_on_create: bool = False
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[PatientFeatureOption] | None = None
    widget: str | None = None
    unit: str | None = None
    help: str | None = None
    derived_from: str | None = None
    transform: PatientFeatureTransform | None = None

    @field_validator("id", "label", "category", mode="before")
    @classmethod
    def _strip_required_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("widget", "unit", "help", "derived_from", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_contract(self) -> "PatientFeatureDefinition":
        if self.dtype == "numeric":
            if self.min is None or self.max is None:
                raise ValueError("numeric features require min and max.")
            if self.options is not None:
                raise ValueError("numeric features must not define options.")
            if self.max < self.min:
                raise ValueError("max must be greater than or equal to min.")
            if self.step is not None and self.step <= 0:
                raise ValueError("step must be positive.")
            if self.default is not None:
                default = _numeric_value(self.default, "default")
                if not self.min <= default <= self.max:
                    raise ValueError("default must be within configured bounds.")
        elif self.dtype == "categorical":
            if not self.options:
                raise ValueError("categorical features require a non-empty options list.")
            if self.min is not None or self.max is not None or self.step is not None:
                raise ValueError("categorical features must not define min/max/step.")
            if self.default is not None and not any(
                _option_matches(self.default, option.value) for option in self.options
            ):
                raise ValueError("default must match one of the configured option values.")
        else:
            if self.options is not None:
                raise ValueError(f"{self.dtype} features must not define options.")
            if self.min is not None or self.max is not None or self.step is not None:
                raise ValueError(f"{self.dtype} features must not define min/max/step.")

        if self.storage == "derived":
            if self.derived_from is None or self.transform is None:
                raise ValueError("derived features require derived_from and transform.")
        elif self.derived_from is not None or self.transform is not None:
            raise ValueError("only derived features may define derived_from/transform.")
        return self


class PatientFeatureCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    features: list[PatientFeatureDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_catalog(self) -> "PatientFeatureCatalog":
        feature_ids = [feature.id for feature in self.features]
        if len(feature_ids) != len(set(feature_ids)):
            raise ValueError("Patient feature catalog contains duplicate feature ids.")

        by_id = {feature.id: feature for feature in self.features}
        for feature in self.features:
            if feature.storage != "derived":
                continue
            source = by_id.get(feature.derived_from or "")
            if source is None:
                raise ValueError(
                    f"Derived feature '{feature.id}' references unknown source "
                    f"'{feature.derived_from}'."
                )
            if source.storage == "derived":
                raise ValueError(
                    f"Derived feature '{feature.id}' must derive from a stored feature."
                )
            if feature.transform == "age" and source.dtype != "date":
                raise ValueError("The age transform requires a date source feature.")
        return self

    def get(self, feature_id: str) -> PatientFeatureDefinition:
        for feature in self.features:
            if feature.id == feature_id:
                return feature
        raise KeyError(feature_id)

    def ids(self) -> list[str]:
        return [feature.id for feature in self.features]

    def clinical_features(self) -> list[PatientFeatureDefinition]:
        return [feature for feature in self.features if feature.storage == "clinical_feature"]

    def storable_features(self) -> list[PatientFeatureDefinition]:
        """Features that may be written to ``clinical_data.clinical_features``."""

        return self.clinical_features()


_catalog: PatientFeatureCatalog | None = None


def load_patient_feature_catalog(path: Path | str | None = None) -> PatientFeatureCatalog:
    catalog_path = _BUILTIN_CATALOG_PATH if path is None else Path(path)
    try:
        raw_payload = catalog_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Unable to read patient feature catalog {catalog_path}: {exc}") from exc
    try:
        payload = json.loads(raw_payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in patient feature catalog {catalog_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"Patient feature catalog must be a JSON object: {catalog_path}.")
    try:
        return PatientFeatureCatalog.model_validate(payload)
    except ValidationError as exc:
        raise RuntimeError(f"Invalid patient feature catalog in {catalog_path}: {exc}") from exc


def get_patient_feature_catalog() -> PatientFeatureCatalog:
    global _catalog
    if _catalog is None:
        _catalog = load_patient_feature_catalog()
    return _catalog


def _reset_patient_feature_catalog_for_tests() -> None:
    global _catalog
    _catalog = None


def _numeric_value(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    return number


def _option_matches(value: Any, option_value: Any) -> bool:
    # bool is a subclass of int; treat it as distinct so JSON true never
    # silently matches option value 1.
    if isinstance(value, bool) or isinstance(option_value, bool):
        return isinstance(value, bool) and isinstance(option_value, bool) and value == option_value
    return value == option_value


def _coerce_feature_value(feature: PatientFeatureDefinition, value: Any) -> Any:
    if feature.dtype == "numeric":
        number = _numeric_value(value, f"Feature '{feature.id}'")
        if feature.min is not None and number < feature.min:
            raise ValueError(
                f"Feature '{feature.id}' must be between {feature.min:g} and {feature.max:g}."
            )
        if feature.max is not None and number > feature.max:
            raise ValueError(
                f"Feature '{feature.id}' must be between {feature.min:g} and {feature.max:g}."
            )
        if feature.step is None or feature.step >= 1:
            if not number.is_integer():
                raise ValueError(f"Feature '{feature.id}' must be an integer value.")
        return int(number) if number.is_integer() else number

    if feature.dtype == "categorical":
        for option in feature.options or []:
            if _option_matches(value, option.value):
                return option.value
        raise ValueError(f"Feature '{feature.id}' has an invalid categorical value.")

    if feature.dtype == "string":
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Feature '{feature.id}' must be a non-empty string.")
        return value.strip()

    if feature.dtype == "date":
        raise ValueError(f"Feature '{feature.id}' must be stored as a patient demographic.")

    raise ValueError(f"Feature '{feature.id}' has an unknown data type.")


def validate_patient_feature_values(
    values: Any,
    *,
    include_defaults: bool = False,
) -> dict[str, Any]:
    """Validate and normalize canonical clinical feature values.

    Only features stored as ``clinical_feature`` may appear. Derived values
    (for example ``age``) and demographic columns must be updated through their
    own patient fields. Unknown ids, wrong types, out-of-range numbers, and
    invalid categorical options raise :class:`PatientFeatureValidationError`.
    """

    if not isinstance(values, dict):
        raise PatientFeatureValidationError("Patient clinical_features must be a JSON object.")

    catalog = get_patient_feature_catalog()
    by_id = {feature.id: feature for feature in catalog.features}
    for feature_id in values:
        feature = by_id.get(feature_id)
        if feature is None:
            unknown = sorted(set(values) - set(by_id))
            raise PatientFeatureValidationError(
                f"Unknown {_LEGACY_CATEGORY} values: {', '.join(unknown)}."
            )
        if feature.storage == "derived":
            raise PatientFeatureValidationError(
                f"Feature '{feature.id}' is derived from '{feature.derived_from}' "
                "and cannot be stored."
            )
        if feature.storage != "clinical_feature":
            raise PatientFeatureValidationError(
                f"Feature '{feature.id}' is a {feature.storage} and cannot be stored "
                "in clinical_features."
            )

    normalized: dict[str, Any] = {}
    for feature in catalog.storable_features():
        if feature.id in values:
            try:
                normalized[feature.id] = _coerce_feature_value(feature, values[feature.id])
            except ValueError as exc:
                raise PatientFeatureValidationError(str(exc)) from exc
        elif include_defaults and feature.default_on_create and feature.default is not None:
            normalized[feature.id] = feature.default
    return normalized


def derived_age_bounds() -> tuple[float, float]:
    feature = get_patient_feature_catalog().get("age")
    if feature.min is None or feature.max is None:
        raise RuntimeError("The canonical age feature requires min and max bounds.")
    return feature.min, feature.max


def patient_feature_value(patient: Any, feature_id: str) -> Any:
    """Read a canonical value from a patient record.

    Clinical values live in ``clinical_data.clinical_features``; demographics
    live in their own columns; derived values are computed on demand.
    """

    feature = get_patient_feature_catalog().get(feature_id)
    clinical_data = patient.clinical_data
    if feature.storage == "clinical_feature":
        return (clinical_data.clinical_features or {}).get(feature.id)
    if feature.storage == "demographic":
        if feature.id == "date_of_birth":
            return clinical_data.date_of_birth
        if feature.id == "diagnosis":
            return clinical_data.diagnosis
        return getattr(clinical_data, feature.id, None)
    if feature.storage == "derived":
        source_value = patient_feature_value(patient, feature.derived_from or "")
        if feature.transform == "age" and source_value is not None:
            return age_on_date(source_value)
        return None
    return None
