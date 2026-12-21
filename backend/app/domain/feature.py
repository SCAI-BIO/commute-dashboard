from dataclasses import dataclass
from typing import Any, Literal

# The legacy loaders keep using the first three categories. Route-scoped
# feature sets may also use the patient-centric COMMUTE categories below.
FeatureCategory = Literal[
    "clinical",
    "medications",
    "adherence",
    "demographics",
    "covid",
    "comorbidities",
    "lifestyle",
]
FeatureDataType = Literal["numeric", "categorical"]


@dataclass(frozen=True)
class Feature:
    id: str
    label: str
    dtype: FeatureDataType
    default: Any
    params: dict[str, Any]
    category: FeatureCategory
