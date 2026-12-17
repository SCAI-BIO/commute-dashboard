"""Optional duck-typed interfaces for loaded components.

These protocols describe common component roles (a prediction model, a
SHAP-style explainer, an anomaly detector). They are structural and opt-in:
a component never needs to inherit from them, so third-party objects and
unpickled classes work unchanged.

The loader core does not import SHAP, scikit-learn, IsolationForest, or any
other model library. A loader only checks the interface named in its config,
and consumers treat a failed check as a component-loading failure.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PredictionModel(Protocol):
    """A component that scores feature rows.

    The signature is intentionally loose; providers adapt inputs to whatever
    their concrete model expects.
    """

    def predict_proba(self, features: Any) -> Any:
        ...


@runtime_checkable
class ShapExplainer(Protocol):
    """A component that returns per-feature SHAP-style contributions."""

    def get_shap_values(self, features: Any) -> Any:
        ...


@runtime_checkable
class AnomalyDetector(Protocol):
    """A component that flags anomalous feature rows."""

    def predict(self, features: Any) -> Any:
        ...


INTERFACES: dict[str, type] = {
    "PredictionModel": PredictionModel,
    "ShapExplainer": ShapExplainer,
    "AnomalyDetector": AnomalyDetector,
}


def interface_names() -> list[str]:
    """Return the registered optional interface names, sorted."""

    return sorted(INTERFACES)


def get_interface(name: str) -> type:
    """Look up an optional interface by its stable descriptor name."""

    try:
        return INTERFACES[name]
    except KeyError as exc:
        available = ", ".join(interface_names()) or "none"
        raise ValueError(
            f"Unknown component interface '{name}'. Known interfaces: {available}."
        ) from exc


def check_interface(component: Any, name: str) -> None:
    """Validate ``component`` structurally against the named interface.

    Raises ``ValueError`` for an unknown interface and ``TypeError`` for a
    component that does not expose the required callable members.
    """

    interface = get_interface(name)
    if isinstance(component, interface):
        return

    expected = sorted(member for member in dir(interface) if not member.startswith("_"))
    missing = [
        member for member in expected if not callable(getattr(component, member, None))
    ]
    detail = (
        f"missing callable member(s): {', '.join(missing)}"
        if missing
        else "structure does not match the protocol"
    )
    raise TypeError(f"Component does not satisfy interface '{name}' ({detail}).")
