from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from .patient_record import Patient, PatientClinicalData
from ..domain.patient_features import validate_patient_feature_values
from ..io.genetics_loader import get_configured_genes
from ..security.basic_auth import DEFAULT_CLINICIAN_ID
from ..services import pgx_service
from ..services.errors import InvalidGeneticsDataError
from ..settings import get_backend_settings
from .database import get_session_factory

DEMO_PATIENT_ID = "00000000-0000-4000-8000-000000000001"
DEMO_SECOND_PATIENT_ID = "00000000-0000-4000-8000-000000000002"

DEMO_GENETICS = {
    "available": True,
    "genes": {
        "CYP2C19": {"allele1": "*1", "allele2": "*2"},
        "CYP2D6": {"allele1": "*1", "allele2": "*1"},
    },
}
SECOND_DEMO_GENETICS = {
    "available": True,
    "genes": {
        "CYP2C19": {"allele1": "*2", "allele2": "*2"},
        "CYP2D6": {"allele1": "*1", "allele2": "*4"},
    },
}
SECOND_DEMO_CLINICAL_FEATURES = {
    "sex_at_birth": 0,
    "family_history": 1,
    "hypertension": 1,
    "obesity": 0,
    "high_cholesterol": 1,
    "diabetes": 0,
    "head_injury": 0,
    "depression": 1,
    "hearing_impairment": 0,
    "hearing_aid": 0,
    "smoking": 0,
    "alcohol": 1,
    "living_alone": 0,
    "social_interaction": 1,
    "physical_activity": 1,
    "loneliness": 0,
    "vision_loss": 0,
    "education": 2,
}


def _demo_genetics(preferred: dict[str, Any] | None = None) -> dict[str, Any]:
    preferred_genes = (preferred or {}).get("genes", {})
    genes: dict[str, dict[str, str]] = {}
    for definition in get_configured_genes():
        pair = preferred_genes.get(definition.id)
        if pair is not None and all(
            pair.get(field) in definition.common_alleles for field in ("allele1", "allele2")
        ):
            genes[definition.id] = {
                "allele1": pair["allele1"],
                "allele2": pair["allele2"],
            }
            continue
        allele = definition.common_alleles[0]
        genes[definition.id] = {"allele1": allele, "allele2": allele}
    return pgx_service.validate_genetics({"available": True, "genes": genes})


def _genetics_are_valid(genetics: dict[str, Any]) -> bool:
    try:
        pgx_service.validate_genetics(genetics)
    except InvalidGeneticsDataError:
        return False
    return True


def _upsert_patient(
    session: Session,
    *,
    patient_id: str,
    clinician_id: str,
    first_name: str,
    last_name: str,
    date_of_birth: date,
    had_covid: bool,
    first_covid_date: date | None,
    clinical_features: dict[str, Any],
    genetics: dict[str, Any],
) -> Patient:
    patient = session.get(Patient, patient_id)
    if patient is None:
        patient = Patient(
            id=patient_id,
            clinician_id=clinician_id,
            first_name=first_name,
            last_name=last_name,
            clinical_data=PatientClinicalData(
                date_of_birth=date_of_birth,
                had_covid=had_covid,
                first_covid_date=first_covid_date,
                clinical_features=clinical_features,
                genetics=genetics,
            ),
        )
        session.add(patient)
    else:
        patient.clinician_id = clinician_id
        if patient.clinical_data is not None and not _genetics_are_valid(patient.clinical_data.genetics):
            patient.clinical_data.genetics = genetics
    return patient


def seed_demo_data() -> None:
    settings = get_backend_settings()
    clinician_id = settings.backend_basic_auth_username or DEFAULT_CLINICIAN_ID
    clinical_defaults = validate_patient_feature_values({}, include_defaults=True)

    with get_session_factory()() as session:
        _upsert_patient(
            session,
            patient_id=DEMO_PATIENT_ID,
            clinician_id=clinician_id,
            first_name="Max",
            last_name="Mustermann",
            date_of_birth=date(1955, 5, 15),
            had_covid=True,
            first_covid_date=date(2022, 3, 14),
            clinical_features=clinical_defaults,
            genetics=_demo_genetics(DEMO_GENETICS),
        )

        _upsert_patient(
            session,
            patient_id=DEMO_SECOND_PATIENT_ID,
            clinician_id=clinician_id,
            first_name="Erika",
            last_name="Mustermann",
            date_of_birth=date(1972, 11, 3),
            had_covid=False,
            first_covid_date=None,
            clinical_features=validate_patient_feature_values(
                SECOND_DEMO_CLINICAL_FEATURES,
                include_defaults=True,
            ),
            genetics=_demo_genetics(SECOND_DEMO_GENETICS),
        )
        session.commit()
