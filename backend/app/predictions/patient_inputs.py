"""Route-declared patient input mappings and read-only resolution.

A patient-centric route declares how each of its model-facing feature ids is
filled from the canonical patient feature catalog. The default is identity
matching by feature id; explicit entries handle aliases, subsets, derived
values, and constants. Providers may additionally attach a code resolver for
transformations that cannot be expressed declaratively.

Resolution is read-only: it never writes to or defaults back into the patient
record. Missing required and optional inputs are reported explicitly, except
for routes that opt into ``patient_input_defaults``: those may use a feature's
declared default at resolution time, without persisting it on the patient.

Treatment plans are deliberately absent from this contract. They are legacy
data and are never a source for patient-centric COMMUTE routes.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..domain.patient_features import (
    PatientFeatureCatalog,
    PatientFeatureDefinition,
    get_patient_feature_catalog,
    patient_feature_value,
)
from ..utils.datetime import age_on_date
from .base import PredictionConfigurationError, PredictionError
from .features import FeatureSchema, coerce_feature_value


PatientInputSourceKind = Literal["patient_feature", "derived", "default"]
PatientInputTransform = Literal["age"]


class PatientInputMappingError(PredictionConfigurationError):
    """Raised when a route's patient input mapping is invalid.

    The route registry isolates this error to the offending route: only that
    route becomes unavailable, with an actionable message naming the route,
    feature, and source.
    """


class PatientInputResolutionError(PredictionError):
    """Raised when a provider resolver returns malformed or invalid values."""


class PatientInputSource(BaseModel):
    """One route feature's source in the canonical patient catalog."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    kind: PatientInputSourceKind
    id: str | None = None
    from_: str | None = Field(default=None, alias="from")
    transform: PatientInputTransform | None = None
    value: Any = None

    @field_validator("id", "from_", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_source(self) -> "PatientInputSource":
        if self.kind == "patient_feature":
            if self.id is None:
                raise ValueError("patient_feature sources require an id.")
            if self.from_ is not None or self.transform is not None:
                raise ValueError("patient_feature sources must not define from/transform.")
        elif self.kind == "derived":
            if self.from_ is None or self.transform is None:
                raise ValueError("derived sources require from and transform.")
            if self.id is not None:
                raise ValueError("derived sources must not define id.")
        else:
            if "value" not in self.model_fields_set:
                raise ValueError("default sources require a value.")
            if self.id is not None or self.from_ is not None or self.transform is not None:
                raise ValueError("default sources must not define id/from/transform.")
        return self

    def metadata(self) -> dict[str, Any]:
        if self.kind == "patient_feature":
            return {"kind": self.kind, "id": self.id}
        if self.kind == "derived":
            return {"kind": self.kind, "from": self.from_, "transform": self.transform}
        return {"kind": self.kind, "value": self.value}


class MissingPatientInput(BaseModel):
    feature_id: str
    label: str
    required: bool


class PatientInputResolution(BaseModel):
    """Read-only resolved route inputs for one patient."""

    route_id: str
    patient_id: str
    values: dict[str, Any] = Field(default_factory=dict)
    missing: list[MissingPatientInput] = Field(default_factory=list)
    sources: dict[str, dict[str, Any]] = Field(default_factory=dict)


ResolverFunction = Callable[[Any], Mapping[str, Any]]


class PatientInputBridge:
    """Validated, immutable patient-to-route input resolver for one route."""

    def __init__(
        self,
        *,
        route_id: str,
        features: Iterable[FeatureSchema],
        mapping: Mapping[str, PatientInputSource],
        catalog: PatientFeatureCatalog,
        resolver: ResolverFunction | None = None,
        use_feature_defaults: bool = False,
    ) -> None:
        self.route_id = route_id
        self.features = list(features)
        self.mapping = dict(mapping)
        self.catalog = catalog
        self.resolver = resolver
        self.use_feature_defaults = use_feature_defaults
        self._feature_by_id = {feature.id: feature for feature in self.features}
        self._validate()

    def _validate(self) -> None:
        unknown = sorted(set(self.mapping) - set(self._feature_by_id))
        if unknown:
            raise PatientInputMappingError(
                f"Route '{self.route_id}' patient input mapping references unknown "
                f"feature(s): {', '.join(unknown)}."
            )

        for feature_id, source in self.mapping.items():
            self._validate_source(self._feature_by_id[feature_id], source)

        missing_sources = [
            feature.id
            for feature in self.features
            if feature.required and feature.id not in self.mapping
        ]
        if missing_sources:
            raise PatientInputMappingError(
                f"Route '{self.route_id}' patient input mapping has no source for "
                f"required feature(s): {', '.join(missing_sources)}."
            )

    def _validate_source(
        self,
        feature: FeatureSchema,
        source: PatientInputSource,
    ) -> None:
        if source.kind == "patient_feature":
            definition = self._catalog_definition(feature, source.id or "")
            if definition.storage == "derived":
                raise PatientInputMappingError(
                    f"Route '{self.route_id}' feature '{feature.id}' maps to derived "
                    f"canonical feature '{definition.id}'; use a derived source."
                )
            self._validate_compatibility(feature, definition)
            return

        if source.kind == "derived":
            definition = self._catalog_definition(feature, source.from_ or "")
            if source.transform == "age":
                if definition.dtype != "date":
                    raise PatientInputMappingError(
                        f"Route '{self.route_id}' feature '{feature.id}' uses the age "
                        f"transform on non-date canonical feature '{definition.id}'."
                    )
                age_definition = self.catalog.get("age")
                self._validate_compatibility(feature, age_definition)
            return

        try:
            coerce_feature_value(feature, source.value)
        except ValueError as exc:
            raise PatientInputMappingError(
                f"Route '{self.route_id}' feature '{feature.id}' has an invalid "
                f"default source value: {exc}"
            ) from exc

    def _catalog_definition(
        self,
        feature: FeatureSchema,
        canonical_id: str,
    ) -> PatientFeatureDefinition:
        try:
            return self.catalog.get(canonical_id)
        except KeyError as exc:
            raise PatientInputMappingError(
                f"Route '{self.route_id}' feature '{feature.id}' references unknown "
                f"canonical patient feature '{canonical_id}'."
            ) from exc

    def _validate_compatibility(
        self,
        feature: FeatureSchema,
        definition: PatientFeatureDefinition,
    ) -> None:
        if feature.dtype == "numeric":
            if definition.dtype != "numeric":
                raise PatientInputMappingError(
                    f"Route '{self.route_id}' feature '{feature.id}' is numeric but "
                    f"canonical feature '{definition.id}' is {definition.dtype}."
                )
            if (
                definition.min is None
                or definition.max is None
                or feature.min is None
                or feature.max is None
                or definition.min < feature.min
                or definition.max > feature.max
            ):
                raise PatientInputMappingError(
                    f"Route '{self.route_id}' feature '{feature.id}' bounds "
                    f"[{feature.min}, {feature.max}] do not contain canonical feature "
                    f"'{definition.id}' bounds [{definition.min}, {definition.max}]."
                )
            return

        if definition.dtype != "categorical":
            raise PatientInputMappingError(
                f"Route '{self.route_id}' feature '{feature.id}' is categorical but "
                f"canonical feature '{definition.id}' is {definition.dtype}."
            )
        route_values = {option.value for option in (feature.options or [])}
        canonical_values = {option.value for option in (definition.options or [])}
        incompatible = sorted(canonical_values - route_values, key=repr)
        if incompatible:
            raise PatientInputMappingError(
                f"Route '{self.route_id}' feature '{feature.id}' does not accept "
                f"canonical feature '{definition.id}' option value(s): "
                f"{', '.join(repr(value) for value in incompatible)}."
            )

    def resolve(self, patient: Any) -> PatientInputResolution:
        if self.resolver is not None:
            raw_values = self._resolver_values(patient)
        else:
            raw_values = {
                feature_id: value
                for feature_id, source in self.mapping.items()
                if (value := self._resolve_source(patient, source)) is not None
            }

        unknown = sorted(set(raw_values) - set(self._feature_by_id))
        if unknown:
            raise PatientInputResolutionError(
                f"Route '{self.route_id}' patient input resolver returned unknown "
                f"feature(s): {', '.join(unknown)}."
            )

        values: dict[str, Any] = {}
        for feature in self.features:
            if feature.id not in raw_values:
                continue
            try:
                values[feature.id] = coerce_feature_value(feature, raw_values[feature.id])
            except ValueError as exc:
                raise PatientInputResolutionError(
                    f"Route '{self.route_id}' resolved an invalid value for feature "
                    f"'{feature.id}': {exc}"
                ) from exc

        used_defaults: set[str] = set()
        if self.use_feature_defaults:
            for feature in self.features:
                if feature.id in values or feature.default is None:
                    continue
                try:
                    values[feature.id] = coerce_feature_value(feature, feature.default)
                except ValueError as exc:
                    raise PatientInputResolutionError(
                        f"Route '{self.route_id}' has an invalid default for feature "
                        f"'{feature.id}': {exc}"
                    ) from exc
                used_defaults.add(feature.id)

        missing = [
            MissingPatientInput(
                feature_id=feature.id,
                label=feature.label,
                required=feature.required,
            )
            for feature in self.features
            if feature.id not in values
        ]
        sources: dict[str, dict[str, Any]] = {}
        for feature in self.features:
            source = self.mapping.get(feature.id)
            if feature.id in used_defaults:
                if source is not None:
                    metadata = source.metadata()
                elif self.resolver is not None:
                    metadata = {"kind": "provider_resolver"}
                else:
                    metadata = {"kind": "route_default"}
                metadata["default_applied"] = True
                metadata["value"] = feature.default
                sources[feature.id] = metadata
                continue
            if source is not None:
                sources[feature.id] = source.metadata()
            elif self.resolver is not None and feature.id in values:
                sources[feature.id] = {"kind": "provider_resolver"}

        return PatientInputResolution(
            route_id=self.route_id,
            patient_id=patient.id,
            values=values,
            missing=missing,
            sources=sources,
        )

    def _resolver_values(self, patient: Any) -> dict[str, Any]:
        assert self.resolver is not None
        raw_values = self.resolver(patient)
        if raw_values is None:
            return {}
        if not isinstance(raw_values, Mapping):
            raise PatientInputResolutionError(
                f"Route '{self.route_id}' patient input resolver must return an object."
            )
        return dict(raw_values)

    def _resolve_source(self, patient: Any, source: PatientInputSource) -> Any:
        if source.kind == "patient_feature":
            return patient_feature_value(patient, source.id or "")
        if source.kind == "derived":
            source_value = patient_feature_value(patient, source.from_ or "")
            if source_value is None:
                return None
            if source.transform == "age":
                return age_on_date(source_value)
            return None
        return source.value


def _identity_source(
    feature: FeatureSchema,
    catalog: PatientFeatureCatalog,
) -> PatientInputSource | None:
    try:
        definition = catalog.get(feature.id)
    except KeyError:
        return None
    if definition.storage == "derived":
        return PatientInputSource(
            kind="derived",
            **{"from": definition.derived_from, "transform": definition.transform},
        )
    return PatientInputSource(kind="patient_feature", id=definition.id)


def _normalize_mapping(
    raw_mapping: Mapping[str, Any] | None,
    features: Iterable[FeatureSchema],
    catalog: PatientFeatureCatalog,
    route_id: str,
) -> dict[str, PatientInputSource]:
    feature_list = list(features)
    mapping: dict[str, PatientInputSource] = {}
    for feature_id, raw_source in (raw_mapping or {}).items():
        if isinstance(raw_source, PatientInputSource):
            mapping[feature_id] = raw_source
            continue
        try:
            mapping[feature_id] = PatientInputSource.model_validate(raw_source)
        except ValidationError as exc:
            raise PatientInputMappingError(
                f"Route '{route_id}' has an invalid patient input source for "
                f"feature '{feature_id}': {exc}"
            ) from exc

    for feature in feature_list:
        if feature.id in mapping:
            continue
        identity = _identity_source(feature, catalog)
        if identity is not None:
            mapping[feature.id] = identity
    return mapping


def _provider_resolver(route: Any) -> ResolverFunction | None:
    resolver = getattr(route, "patient_input_resolver", None)
    if resolver is not None:
        resolve = getattr(resolver, "resolve", None)
        if not callable(resolve):
            raise PatientInputMappingError(
                "Provider patient_input_resolver must define resolve(patient)."
            )
        return resolve
    resolve = getattr(route, "resolve_patient_inputs", None)
    if callable(resolve):
        return resolve
    return None


def _provider_mapping(route: Any) -> Mapping[str, Any] | None:
    resolver = getattr(route, "patient_input_resolver", None)
    if resolver is not None:
        mapping = getattr(resolver, "mapping", None)
        if mapping is not None:
            return mapping
    mapping = getattr(route, "patient_input_mapping", None)
    if mapping is not None:
        return mapping
    return None


def build_route_patient_input_bridge(
    route_config: Any,
    route: Any,
    descriptor: Any,
    *,
    catalog: PatientFeatureCatalog | None = None,
) -> PatientInputBridge | None:
    """Build a route's bridge, or ``None`` when the route did not opt in.

    A route opts in by declaring ``patient_inputs`` in configuration, by
    exposing ``patient_input_mapping``/``patient_input_resolver``, or by
    implementing ``resolve_patient_inputs(patient)``. Routes that do not opt in
    keep their existing behavior and return 404 from the resolver endpoint.
    """

    catalog = catalog or get_patient_feature_catalog()
    route_id = route_config.id
    config_mapping = getattr(route_config, "patient_inputs", None)
    provider_mapping = _provider_mapping(route)
    resolver = _provider_resolver(route)
    opted_in = config_mapping is not None or provider_mapping is not None or resolver is not None
    if not opted_in:
        return None

    # Configuration is explicit and wins over provider defaults. An empty
    # mapping still means "use identity matching for this route".
    declared = config_mapping if config_mapping is not None else provider_mapping
    mapping = _normalize_mapping(declared, descriptor.features, catalog, route_id)
    return PatientInputBridge(
        route_id=route_id,
        features=descriptor.features,
        mapping=mapping,
        catalog=catalog,
        resolver=resolver,
        use_feature_defaults=getattr(route_config, "patient_input_defaults", False),
    )
