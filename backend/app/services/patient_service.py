from datetime import date
from typing import Any

from ..domain.patient_features import (
    PatientFeatureValidationError,
    derived_age_bounds,
    validate_patient_feature_values,
)
from ..persistence.patient_repository import PatientRepository
from ..persistence.patient_record import Patient
from ..schemas.patient_schema import (
    PatientCreate,
    PatientGeneticsUpdate,
    PatientUpdate,
)
from ..utils.datetime import age_on_date
from . import pgx_service
from .errors import (
    InvalidGeneticsDataError,
    InvalidPatientDataError,
    InvalidPatientFeatureUpdateError,
    PatientNotFoundError,
)


def validate_patient_age(date_of_birth: date) -> None:
    age = age_on_date(date_of_birth)
    minimum, maximum = derived_age_bounds()
    if age < minimum or age > maximum:
        raise InvalidPatientDataError(
            f"Derived age must be between {minimum:g} and {maximum:g}."
        )


def validate_covid_history(had_covid: bool, first_covid_date: date | None) -> None:
    if not had_covid:
        if first_covid_date is not None:
            raise InvalidPatientDataError(
                "first_covid_date must be empty when had_covid is false."
            )
        return
    if first_covid_date is not None and first_covid_date > date.today():
        raise InvalidPatientDataError("first_covid_date cannot be in the future.")


class PatientService:
    def __init__(self, repository: PatientRepository):
        self._repository = repository

    def create_patient(self, clinician_id: str, payload: PatientCreate) -> Patient:
        clinical_data = payload.clinical_data
        validate_patient_age(clinical_data.date_of_birth)
        validate_covid_history(clinical_data.had_covid, clinical_data.first_covid_date)
        try:
            clinical_features = validate_patient_feature_values(
                clinical_data.clinical_features,
                include_defaults=True,
            )
        except PatientFeatureValidationError as exc:
            raise InvalidPatientDataError(str(exc)) from exc
        try:
            genetics = pgx_service.validate_genetics(clinical_data.genetics)
        except InvalidGeneticsDataError as exc:
            raise InvalidPatientDataError(str(exc)) from exc
        return self._repository.create_patient(
            clinician_id=clinician_id,
            patient_values=payload.model_dump(exclude={"clinical_data"}),
            clinical_values={
                **clinical_data.model_dump(exclude={"clinical_features", "genetics"}),
                "clinical_features": clinical_features,
                "genetics": genetics,
            },
        )

    def list_patients(self, clinician_id: str) -> list[Patient]:
        return self._repository.list_patients(clinician_id)

    def get_patient(self, clinician_id: str, patient_id: str) -> Patient:
        patient = self._repository.get_patient(clinician_id, patient_id)
        if patient is None:
            raise PatientNotFoundError("Patient not found.")
        return patient

    def update_patient(self, clinician_id: str, patient_id: str, payload: PatientUpdate) -> Patient:
        patient = self.get_patient(clinician_id, patient_id)
        patient_updates = payload.model_dump(
            include={"first_name", "last_name"},
            exclude_unset=True,
        )
        clinical_updates: dict[str, Any] = {}
        if payload.date_of_birth is not None:
            try:
                validate_patient_age(payload.date_of_birth)
            except InvalidPatientDataError as exc:
                raise InvalidPatientFeatureUpdateError(str(exc)) from exc
            clinical_updates["date_of_birth"] = payload.date_of_birth
        had_covid = (
            payload.had_covid
            if payload.had_covid is not None
            else bool(patient.clinical_data.had_covid)
        )
        date_supplied = "first_covid_date" in payload.model_fields_set
        first_covid_date = (
            payload.first_covid_date
            if date_supplied
            else patient.clinical_data.first_covid_date
        )
        if payload.had_covid is False and not date_supplied:
            first_covid_date = None
        try:
            validate_covid_history(had_covid, first_covid_date)
        except InvalidPatientDataError as exc:
            raise InvalidPatientFeatureUpdateError(str(exc)) from exc
        if payload.had_covid is not None:
            clinical_updates["had_covid"] = payload.had_covid
        if date_supplied:
            clinical_updates["first_covid_date"] = payload.first_covid_date
        elif payload.had_covid is False:
            clinical_updates["first_covid_date"] = None
        if payload.clinical_features is not None:
            try:
                validated = validate_patient_feature_values(payload.clinical_features)
            except PatientFeatureValidationError as exc:
                raise InvalidPatientFeatureUpdateError(str(exc)) from exc
            clinical_updates["clinical_features"] = {
                **(patient.clinical_data.clinical_features or {}),
                **validated,
            }
        return self._repository.update_patient_profile(
            patient,
            patient_updates=patient_updates,
            clinical_updates=clinical_updates,
        )

    def update_patient_genetics(
        self,
        clinician_id: str,
        patient_id: str,
        payload: PatientGeneticsUpdate,
    ) -> Patient:
        patient = self.get_patient(clinician_id, patient_id)
        try:
            genetics = pgx_service.validate_genetics(payload.model_dump())
        except InvalidGeneticsDataError as exc:
            raise InvalidPatientDataError(str(exc)) from exc
        return self._repository.update_patient_genetics(patient, genetics)

    def delete_patient(self, clinician_id: str, patient_id: str) -> None:
        self._repository.delete_patient(self.get_patient(clinician_id, patient_id))
