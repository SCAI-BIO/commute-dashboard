import math

import pytest
from pydantic import ValidationError

from app.schemas.prediction_envelope import (
    SCHEMA_VERSION,
    OutputBlock,
    PredictionEnvelope,
    validate_output_value,
)


VALID_BLOCKS = [
    ("classification", {"label": "Resistant", "score": 0.8}),
    ("regression", {"value": 1.2, "unit": "mg"}),
    ("score", {"value": 0.4, "range": [0, 1]}),
    ("shap", [{"feature_id": "age", "shap_value": 0.1}]),
    ("text_explanation", "Some **markdown** explanation."),
    ("embedding", {"points": [[0.1, 0.2], [0.3, 0.4]]}),
    ("anomaly", True),
    ("table", {"columns": ["a"], "rows": [[1], [2]]}),
    (
        "cif_curve",
        {
            "time": [0, 3, 6],
            "values": [0.1, 0.2, 0.3],
            "lower": [0.0, 0.1, 0.2],
            "upper": [0.2, 0.3, 0.4],
            "unit": "months",
        },
    ),
    ("counterfactual_cif_curve", {"time": [0, 3], "values": [0.2, 0.3]}),
    (
        "ite",
        {
            "estimate": 0.1,
            "time": [0, 3],
            "difference": [0.01, 0.05],
            "lower": 0.0,
            "upper": 0.2,
            "unit": "risk difference",
        },
    ),
    ("json", {"nested": {"values": [1, 2, 3]}}),
]


@pytest.mark.parametrize(("output_type", "value"), VALID_BLOCKS)
def test_output_block_accepts_every_builtin_type(output_type: str, value) -> None:
    block = OutputBlock(
        type=output_type,
        id=f"{output_type}-block",
        label=output_type,
        value=value,
        metadata={"route_specific": True},
    )

    assert block.type == output_type
    assert block.metadata == {"route_specific": True}


def test_envelope_carries_schema_version_and_validates_blocks() -> None:
    envelope = PredictionEnvelope(
        route_id="route-a",
        features={"x": 1},
        outputs=[
            OutputBlock(type="regression", id="out", label="Out", value={"value": 2.5}),
        ],
        model={"type": "dummy"},
        disclaimer="demo",
        warnings=["heads up"],
    )

    assert envelope.schema_version == SCHEMA_VERSION
    assert envelope.outputs[0].value["value"] == 2.5
    assert envelope.warnings == ["heads up"]


def test_extra_value_and_metadata_fields_are_preserved() -> None:
    block = OutputBlock(
        type="classification",
        id="prediction",
        label="Prediction",
        value={
            "label": "Resistant",
            "score": 0.75,
            "route_specific": {"nested": [1, 2]},
        },
        metadata={"scenario": "factual", "extra": "kept"},
    )

    assert block.value["route_specific"] == {"nested": [1, 2]}
    assert block.metadata["scenario"] == "factual"


def test_missing_optional_fields_are_valid() -> None:
    assert OutputBlock(
        type="classification",
        id="p",
        label="Prediction",
        value={"label": "Responsive", "score": 0.2},
    ).value == {"label": "Responsive", "score": 0.2}
    assert OutputBlock(
        type="regression",
        id="r",
        label="Regression",
        value={"value": 1},
    ).value == {"value": 1.0}
    assert OutputBlock(
        type="cif_curve",
        id="c",
        label="CIF",
        value={"time": [0], "values": [0.5]},
    ).value == {"time": [0.0], "values": [0.5]}
    assert OutputBlock(
        type="ite",
        id="i",
        label="ITE",
        value={"estimate": 0.3},
    ).value == {"estimate": 0.3}


@pytest.mark.parametrize(
    ("output_type", "value"),
    [
        ("classification", {"score": 0.5}),
        ("classification", {"label": "Resistant"}),
        ("classification", {"label": "Resistant", "score": "high"}),
        ("regression", {}),
        ("regression", {"value": "one"}),
        ("score", {"range": [0, 1]}),
        ("shap", {"feature_id": "age"}),
        ("text_explanation", 123),
        ("embedding", {}),
        ("anomaly", 1),
        ("anomaly", "yes"),
        ("table", {"columns": ["a"]}),
        ("table", {"rows": [[1]]}),
        ("cif_curve", {"values": [0.1]}),
        ("cif_curve", {"time": [0, 1], "values": [0.1]}),
        ("counterfactual_cif_curve", {"time": [0], "values": [0.1, 0.2]}),
        ("ite", {"time": [0], "difference": [0.1]}),
        ("ite", {"estimate": 0.1, "time": [0, 1], "difference": [0.1]}),
        ("json", {"value": float("nan")}),
    ],
)
def test_missing_or_malformed_core_fields_are_rejected(output_type: str, value) -> None:
    with pytest.raises((ValidationError, ValueError)):
        OutputBlock(type=output_type, id="block", label="Block", value=value)


@pytest.mark.parametrize("non_finite", [math.nan, math.inf, -math.inf])
def test_non_finite_curve_values_are_rejected(non_finite: float) -> None:
    with pytest.raises(ValidationError):
        OutputBlock(
            type="cif_curve",
            id="cif",
            label="CIF",
            value={"time": [0, 1], "values": [0.1, non_finite]},
        )
    with pytest.raises(ValidationError):
        OutputBlock(
            type="ite",
            id="ite",
            label="ITE",
            value={"estimate": non_finite},
        )


def test_ite_ci_array_lengths_must_match_time() -> None:
    with pytest.raises(ValidationError):
        OutputBlock(
            type="ite",
            id="ite",
            label="ITE",
            value={
                "estimate": 0.1,
                "time": [0, 1],
                "difference": [0.1, 0.2],
                "lower": [0.0],
            },
        )


def test_unknown_output_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        OutputBlock(type="bogus", id="x", label="X", value={})
    with pytest.raises(ValueError):
        validate_output_value("bogus", {})


def test_duplicate_output_ids_are_rejected() -> None:
    with pytest.raises(ValidationError):
        PredictionEnvelope(
            route_id="route",
            features={},
            outputs=[
                OutputBlock(type="anomaly", id="same", label="One", value=False),
                OutputBlock(type="anomaly", id="same", label="Two", value=True),
            ],
        )
