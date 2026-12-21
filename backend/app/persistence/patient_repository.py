from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .patient_record import Patient, PatientClinicalData
from ..utils.datetime import utc_now


class PatientRepository:
    def __init__(self, session: Session):
        self._session = session

    def create_patient(
        self,
        *,
        clinician_id: str,
        patient_values: dict[str, Any],
        clinical_values: dict[str, Any],
    ) -> Patient:
        patient = Patient(clinician_id=clinician_id, **patient_values)
        patient.clinical_data = PatientClinicalData(**clinical_values)
        self._session.add(patient)
        self._session.commit()
        return patient

    def list_patients(self, clinician_id: str) -> list[Patient]:
        statement = (
            select(Patient)
            .options(selectinload(Patient.clinical_data))
            .where(Patient.clinician_id == clinician_id)
            .order_by(Patient.created_at.desc())
        )
        return list(self._session.scalars(statement))

    def get_patient(self, clinician_id: str, patient_id: str) -> Patient | None:
        statement = (
            select(Patient)
            .options(selectinload(Patient.clinical_data))
            .where(Patient.clinician_id == clinician_id, Patient.id == patient_id)
        )
        return self._session.scalar(statement)

    def update_patient(
        self,
        patient: Patient,
        patient_updates: dict[str, Any],
    ) -> Patient:
        for key, value in patient_updates.items():
            setattr(patient, key, value)
        patient.updated_at = utc_now()
        self._session.commit()
        return patient

    def update_patient_profile(
        self,
        patient: Patient,
        *,
        patient_updates: dict[str, Any],
        clinical_updates: dict[str, Any],
    ) -> Patient:
        for key, value in patient_updates.items():
            setattr(patient, key, value)
        for key, value in clinical_updates.items():
            setattr(patient.clinical_data, key, value)
        patient.updated_at = utc_now()
        self._session.commit()
        return patient

    def update_patient_genetics(self, patient: Patient, genetics: dict[str, Any]) -> Patient:
        patient.clinical_data.genetics = genetics
        patient.updated_at = utc_now()
        self._session.commit()
        return patient

    def delete_patient(self, patient: Patient) -> None:
        self._session.delete(patient)
        self._session.commit()
