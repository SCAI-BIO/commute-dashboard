"""Component-loader protocol, registry, and the built-in pickle loader.

A loader has a stable id, validates its own JSON config, and loads a component
of any shape (model, explainer, anomaly detector, preprocessor, bundle).
Loaders are registered in code only; route config selects an id and can never
import a module or execute arbitrary code. Providers can add in-process
factories, remote clients, ONNX/joblib adapters, and so on by registering a
new loader, without changing this module's registry or the route core.

The built-in ``pickle`` loader is one mechanism among several. It loads
operator-supplied files. **Pickle artifacts execute arbitrary code when
opened**, so paths must come from trusted operator configuration, never from an
API request or user input.

The core route registry does not import this module; pickle is not a required
dependency of the prediction-route contract.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from threading import Lock
from typing import Any, Protocol, runtime_checkable

from .components import ComponentLoadError
from .interfaces import check_interface, interface_names


@runtime_checkable
class ComponentLoader(Protocol):
    """A code-level component loader selected by id."""

    loader_id: str

    def validate(self, config: dict[str, Any]) -> None:
        """Raise on invalid config. Must not run the expensive load."""

    def load(self, config: dict[str, Any]) -> Any:
        """Load and return the component described by ``config``."""


class LoaderRegistry:
    """Registry of named component loaders.

    Registration is code-only. Lookups fail with a ``ComponentLoadError`` so a
    provider can let a route be marked unavailable without taking down other
    routes.
    """

    def __init__(self) -> None:
        self._loaders: dict[str, ComponentLoader] = {}

    def register(
        self,
        loader: ComponentLoader,
        *,
        loader_id: str | None = None,
        replace: bool = False,
    ) -> None:
        effective_id = loader_id if loader_id is not None else getattr(loader, "loader_id", None)
        if not isinstance(effective_id, str) or not effective_id.strip():
            raise ComponentLoadError(
                "Component loader must define a non-empty string loader_id."
            )
        normalized_id = effective_id.strip()
        if not callable(getattr(loader, "validate", None)):
            raise ComponentLoadError(
                f"Component loader '{normalized_id}' must define validate(config)."
            )
        if not callable(getattr(loader, "load", None)):
            raise ComponentLoadError(
                f"Component loader '{normalized_id}' must define load(config)."
            )
        if normalized_id in self._loaders and not replace:
            available = ", ".join(self.loader_ids()) or "none"
            raise ComponentLoadError(
                f"Duplicate component loader id '{normalized_id}'. "
                f"Registered loaders: {available}."
            )
        self._loaders[normalized_id] = loader

    def get(self, loader_id: str) -> ComponentLoader:
        try:
            return self._loaders[loader_id]
        except KeyError as exc:
            available = ", ".join(self.loader_ids()) or "none"
            raise ComponentLoadError(
                f"Unknown component loader '{loader_id}'. "
                f"Registered loaders: {available}."
            ) from exc

    def __contains__(self, loader_id: object) -> bool:
        return loader_id in self._loaders

    def loader_ids(self) -> list[str]:
        return sorted(self._loaders)

    def clear(self) -> None:
        self._loaders.clear()


_PICKLE_ALLOWED_CONFIG_KEYS = {"path", "interface"}


class PickleLoader:
    """Load a component from an operator-supplied pickle file.

    Config keys:

    - ``path`` (required): absolute or relative path to a pickle file.
    - ``interface`` (optional): one of the names in
      :data:`app.predictions.interfaces.INTERFACES`.

    The loader does not assume a component role; it can return a model, an
    explainer, an anomaly detector, a preprocessor, or a bundle. Results are
    cached per resolved path plus file mtime/size so reloads are predictable.
    """

    loader_id = "pickle"

    def __init__(self) -> None:
        self._cache: dict[tuple[str, int, int], Any] = {}
        self._lock = Lock()

    def validate(self, config: dict[str, Any]) -> None:
        self._parse_config(config)

    def load(self, config: dict[str, Any]) -> Any:
        path, interface = self._parse_config(config)
        try:
            stat_result = path.stat()
        except OSError as exc:
            raise ComponentLoadError(
                f"Pickle loader could not stat config key 'path' '{path}': {exc}"
            ) from exc

        cache_key = (str(path), stat_result.st_mtime_ns, stat_result.st_size)
        with self._lock:
            if cache_key in self._cache:
                component = self._cache[cache_key]
            else:
                try:
                    with path.open("rb") as handle:
                        component = pickle.load(handle)
                except Exception as exc:
                    raise ComponentLoadError(
                        f"Pickle loader could not load config key 'path' '{path}': {exc}"
                    ) from exc
                self._cache[cache_key] = component

        if interface is not None:
            try:
                check_interface(component, interface)
            except (TypeError, ValueError) as exc:
                raise ComponentLoadError(
                    f"Pickle loader config key 'path' '{path}' does not satisfy "
                    f"interface '{interface}': {exc}"
                ) from exc
        return component

    @property
    def cache_size(self) -> int:
        return len(self._cache)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _parse_config(self, config: dict[str, Any]) -> tuple[Path, str | None]:
        if not isinstance(config, dict):
            raise ComponentLoadError(
                "Pickle loader config must be an object with a 'path' key."
            )
        unknown = sorted(set(config) - _PICKLE_ALLOWED_CONFIG_KEYS)
        if unknown:
            raise ComponentLoadError(
                "Pickle loader does not support config key(s): "
                f"{', '.join(unknown)}. Supported keys: path, interface."
            )

        raw_path = config.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ComponentLoadError(
                "Pickle loader config key 'path' must be a non-empty string."
            )
        path = Path(raw_path).expanduser()
        if not path.exists():
            raise ComponentLoadError(
                f"Pickle loader config key 'path' does not exist: {path}."
            )
        if not path.is_file():
            raise ComponentLoadError(
                f"Pickle loader config key 'path' must point to a file: {path}."
            )

        raw_interface = config.get("interface")
        if raw_interface is None:
            return path.resolve(), None
        if not isinstance(raw_interface, str) or not raw_interface.strip():
            raise ComponentLoadError(
                "Pickle loader config key 'interface' must be a non-empty string."
            )
        interface = raw_interface.strip()
        if interface not in interface_names():
            available = ", ".join(interface_names()) or "none"
            raise ComponentLoadError(
                f"Pickle loader config key 'interface' has unknown interface "
                f"'{interface}'. Known interfaces: {available}."
            )
        return path.resolve(), interface


_default_loader_registry: LoaderRegistry | None = None


def get_default_loader_registry() -> LoaderRegistry:
    """Return the process-wide registry with built-in loaders registered."""

    global _default_loader_registry
    if _default_loader_registry is None:
        registry = LoaderRegistry()
        registry.register(PickleLoader())
        _default_loader_registry = registry
    return _default_loader_registry


def register_loader(
    loader_id: str, loader: ComponentLoader, *, replace: bool = False
) -> None:
    """Register a loader on the process-wide registry, by id."""

    get_default_loader_registry().register(loader, loader_id=loader_id, replace=replace)


def get_loader(loader_id: str) -> ComponentLoader:
    """Look up a loader on the process-wide registry."""

    return get_default_loader_registry().get(loader_id)


def loader_ids() -> list[str]:
    """Return the ids registered on the process-wide registry."""

    return get_default_loader_registry().loader_ids()


def _reset_loader_registry_for_tests() -> None:
    global _default_loader_registry
    _default_loader_registry = None
