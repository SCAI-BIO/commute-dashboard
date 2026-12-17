"""Provider-facing component descriptors and lazy component resolution.

Providers describe the components a route needs with plain dictionaries:

    {"id": "primary-model", "role": "model", "loader": "pickle",
     "config": {"path": "/models/model.pkl", "interface": "PredictionModel"}}

``required`` defaults to ``True``. The provider owns the descriptor list and
calls :class:`ComponentRegistry`; the route-registry core never parses it and
never learns component roles, formats, or file paths.

Component-loading failures raise :class:`ComponentLoadError`. The route
registry catches that error while building a route, marks only that route
unavailable, and leaves other routes untouched. Any other provider or
configuration error keeps the fail-fast behavior introduced in #4.
"""

from __future__ import annotations

from threading import Lock
from typing import TYPE_CHECKING, Any, Iterable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .base import PredictionError


if TYPE_CHECKING:  # pragma: no cover - typing only
    from .loaders import LoaderRegistry


class ComponentLoadError(PredictionError):
    """Raised when a component cannot be validated, loaded, or resolved.

    The optional attributes carry structured context for logs and tests; the
    message always names the route, component, and loader involved.
    """

    def __init__(
        self,
        message: str,
        *,
        route_id: str | None = None,
        component_id: str | None = None,
        loader_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.route_id = route_id
        self.component_id = component_id
        self.loader_id = loader_id


class ComponentDescriptor(BaseModel):
    """A provider-owned description of one loadable component."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    loader: str = Field(min_length=1)
    config: dict[str, Any] = Field(default_factory=dict)
    required: bool = True

    @field_validator("id", "role", "loader", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()


class ComponentRegistry:
    """Resolve a route's component descriptors lazily, cached, and thread-safe.

    Construction validates every descriptor, resolves its loader, and runs the
    loader's config validation. That is cheap and catches missing files before
    the first request. The heavy ``load`` call is deferred until ``get`` /
    ``require`` is first used and is then cached for the process lifetime of
    this registry.

    A required component failure raises :class:`ComponentLoadError`; an
    optional component failure is recorded and ``get`` returns ``None`` so the
    provider can omit the corresponding optional output.
    """

    def __init__(
        self,
        components: Iterable[ComponentDescriptor | dict[str, Any]],
        *,
        route_id: str,
        loaders: "LoaderRegistry | None" = None,
    ) -> None:
        if not isinstance(route_id, str) or not route_id.strip():
            raise ComponentLoadError("Component registry requires a non-empty route id.")
        self.route_id = route_id.strip()

        if loaders is None:
            # Imported lazily to keep the component/descriptor layer free of
            # loader formats (and to avoid a module import cycle).
            from .loaders import get_default_loader_registry

            loaders = get_default_loader_registry()
        self.loaders = loaders

        self._descriptors: dict[str, ComponentDescriptor] = {}
        self._components: dict[str, Any] = {}
        self._unavailable: dict[str, ComponentLoadError] = {}
        self._load_lock = Lock()

        for raw_descriptor in components:
            descriptor = self._coerce_descriptor(raw_descriptor)
            if descriptor.id in self._descriptors:
                raise ComponentLoadError(
                    f"Route '{self.route_id}' declares duplicate component id "
                    f"'{descriptor.id}'.",
                    route_id=self.route_id,
                    component_id=descriptor.id,
                )
            self._descriptors[descriptor.id] = descriptor
            self._validate_component(descriptor)

    # ------------------------------------------------------------------
    # Provider-facing API
    # ------------------------------------------------------------------

    def require(self, component_id: str) -> Any:
        """Return a component, loading it on first use.

        Raises :class:`ComponentLoadError` when the component is unknown or
        unavailable, including optional components the provider now needs.
        """

        descriptor = self._descriptor(component_id)
        if component_id in self._unavailable:
            raise self._unavailable[component_id]
        self.get(component_id)
        if component_id not in self._components:
            raise self._unavailable.get(
                component_id,
                ComponentLoadError(
                    f"Route '{self.route_id}' component '{component_id}' is unavailable.",
                    route_id=self.route_id,
                    component_id=component_id,
                    loader_id=descriptor.loader,
                ),
            )
        return self._components[component_id]

    def get(self, component_id: str) -> Any | None:
        """Load a component lazily and return it.

        Required failures raise :class:`ComponentLoadError`. Optional failures
        are recorded and return ``None`` so the provider can omit an optional
        output while the route remains available.
        """

        descriptor = self._descriptor(component_id)
        unavailable = self._unavailable.get(component_id)
        if unavailable is not None:
            if descriptor.required:
                raise unavailable
            return None
        if component_id in self._components:
            return self._components[component_id]

        with self._load_lock:
            unavailable = self._unavailable.get(component_id)
            if unavailable is not None:
                if descriptor.required:
                    raise unavailable
                return None
            if component_id in self._components:
                return self._components[component_id]

            try:
                loader = self._loader(descriptor)
                # Re-validate so reset() and loaders that rely on load() alone
                # still produce actionable config errors.
                loader.validate(dict(descriptor.config))
                component = loader.load(dict(descriptor.config))
            except ComponentLoadError as exc:
                self._record_load_failure(descriptor, exc)
                if descriptor.required:
                    raise self._unavailable[component_id] from exc
                return None
            except Exception as exc:
                self._record_load_failure(descriptor, ComponentLoadError(str(exc)))
                if descriptor.required:
                    raise self._unavailable[component_id] from exc
                return None

            self._components[component_id] = component
            return component

    def is_available(self, component_id: str) -> bool:
        """Whether the component validated successfully and has not failed."""

        self._descriptor(component_id)
        return component_id not in self._unavailable

    def descriptor(self, component_id: str) -> ComponentDescriptor | None:
        """Return a declared descriptor, or ``None`` for an unknown id."""

        return self._descriptors.get(component_id)

    @property
    def descriptors(self) -> tuple[ComponentDescriptor, ...]:
        return tuple(self._descriptors.values())

    def component_ids(self) -> list[str]:
        return list(self._descriptors)

    def unavailable_ids(self) -> list[str]:
        return sorted(self._unavailable)

    def unavailable(self) -> dict[str, str]:
        return {component_id: str(error) for component_id, error in self._unavailable.items()}

    def reset(self) -> None:
        """Clear cached components and optional failures.

        The next access reloads through the loader. Reset hooks make tests and
        operators able to observe fresh artifact state without rebuilding the
        route.
        """

        with self._load_lock:
            self._components.clear()
            self._unavailable.clear()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _coerce_descriptor(
        self, raw_descriptor: ComponentDescriptor | dict[str, Any]
    ) -> ComponentDescriptor:
        if isinstance(raw_descriptor, ComponentDescriptor):
            return raw_descriptor
        try:
            return ComponentDescriptor.model_validate(raw_descriptor)
        except ValidationError as exc:
            raise ComponentLoadError(
                f"Route '{self.route_id}' has an invalid component descriptor: {exc}",
                route_id=self.route_id,
            ) from exc

    def _descriptor(self, component_id: str) -> ComponentDescriptor:
        try:
            return self._descriptors[component_id]
        except KeyError as exc:
            available = ", ".join(sorted(self._descriptors)) or "none"
            raise ComponentLoadError(
                f"Route '{self.route_id}' has no component '{component_id}'. "
                f"Declared components: {available}.",
                route_id=self.route_id,
                component_id=component_id,
            ) from exc

    def _loader(self, descriptor: ComponentDescriptor):
        return self.loaders.get(descriptor.loader)

    def _validate_component(self, descriptor: ComponentDescriptor) -> None:
        try:
            loader = self._loader(descriptor)
            loader.validate(dict(descriptor.config))
        except ComponentLoadError as exc:
            failure = self._contextual_error(descriptor, exc, "validation")
        except Exception as exc:
            failure = self._contextual_error(descriptor, ComponentLoadError(str(exc)), "validation")
        else:
            return

        if descriptor.required:
            raise failure
        self._unavailable[descriptor.id] = failure

    def _record_load_failure(
        self, descriptor: ComponentDescriptor, error: ComponentLoadError
    ) -> None:
        self._unavailable[descriptor.id] = self._contextual_error(descriptor, error, "load")

    def _contextual_error(
        self,
        descriptor: ComponentDescriptor,
        error: ComponentLoadError,
        action: str,
    ) -> ComponentLoadError:
        return ComponentLoadError(
            f"Route '{self.route_id}' component '{descriptor.id}' "
            f"(role '{descriptor.role}', loader '{descriptor.loader}') "
            f"failed {action}: {error}",
            route_id=self.route_id,
            component_id=descriptor.id,
            loader_id=descriptor.loader,
        )
