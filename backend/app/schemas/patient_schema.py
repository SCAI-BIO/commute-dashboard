from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ClinicalDataCreate(BaseModel):
    date_of_birth: date
    had_covid: bool = False
    first_covid_date: date | None = None
    clinical_features: dict[str, Any] = Field(default_factory=dict)
    genetics: dict[str, Any] = Field(default_factory=dict)
    proteomics: dict[str, Any] = Field(default_factory=dict)


class ClinicalDataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date_of_birth: date
    had_covid: bool
    first_covid_date: date | None
    clinical_features: dict[str, Any]
    genetics: dict[str, Any]
    proteomics: dict[str, Any]


class PatientCreate(BaseModel):
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    clinical_data: ClinicalDataCreate


class PatientUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1)
    last_name: str | None = Field(default=None, min_length=1)
    date_of_birth: date | None = None
    had_covid: bool | None = None
    first_covid_date: date | None = None
    # Partial merge into the patient's canonical clinical feature values.
    clinical_features: dict[str, Any] | None = None


class PatientGeneticsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    genes: dict[str, Any] = Field(default_factory=dict)


class PatientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    clinician_id: str
    first_name: str
    last_name: str
    clinical_data: ClinicalDataRead
    created_at: datetime
    updated_at: datetime


class MissingPatientInputRead(BaseModel):
    feature_id: str
    label: str
    required: bool


class PatientRouteInputsRead(BaseModel):
    route_id: str
    patient_id: str
    values: dict[str, Any]
    missing: list[MissingPatientInputRead]
    sources: dict[str, dict[str, Any]]
