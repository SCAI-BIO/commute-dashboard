"""Code-level provider registry.

Providers are registered by id at import time (or by tests). Config can only
select one of these ids; it cannot import arbitrary modules.
"""

from __future__ import annotations

from .base import PredictionConfigurationError, RouteProvider, UnknownProviderError


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, RouteProvider] = {}

    def register(self, provider: RouteProvider) -> None:
        provider_id = getattr(provider, "provider_id", None)
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise PredictionConfigurationError("Provider must define a non-empty string provider_id.")
        normalized_id = provider_id.strip()
        if normalized_id in self._providers:
            raise PredictionConfigurationError(f"Duplicate provider id '{normalized_id}'.")
        if not callable(getattr(provider, "validate_config", None)):
            raise PredictionConfigurationError(
                f"Provider '{normalized_id}' must define validate_config(config)."
            )
        if not callable(getattr(provider, "build", None)):
            raise PredictionConfigurationError(
                f"Provider '{normalized_id}' must define build(route_config)."
            )
        self._providers[normalized_id] = provider

    def get(self, provider_id: str) -> RouteProvider:
        try:
            return self._providers[provider_id]
        except KeyError as exc:
            available = ", ".join(sorted(self._providers)) or "none"
            raise UnknownProviderError(
                f"Unknown prediction provider '{provider_id}'. Registered providers: {available}."
            ) from exc

    def __contains__(self, provider_id: object) -> bool:
        return provider_id in self._providers

    def provider_ids(self) -> list[str]:
        return sorted(self._providers)

    def clear(self) -> None:
        self._providers.clear()


_default_registry: ProviderRegistry | None = None


def get_default_provider_registry() -> ProviderRegistry:
    """Return the process-wide registry with built-in providers registered."""

    global _default_registry
    if _default_registry is None:
        registry = ProviderRegistry()
        # Imported lazily so importing the core does not drag in model formats.
        from .commute_fraunhofer_provider import CommuteFraunhoferProvider
        from .commute_ndd_provider import CommuteNddProvider

        registry.register(CommuteNddProvider())
        registry.register(CommuteFraunhoferProvider())
        _default_registry = registry
    return _default_registry


def _reset_provider_registry_for_tests() -> None:
    global _default_registry
    _default_registry = None
