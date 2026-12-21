from collections.abc import Iterator
from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest

from app.domain.patient_features import validate_patient_feature_values
from app.persistence.database import _reset_database_for_tests
from app.persistence.demo_data import (
    DEMO_PATIENT_ID,
    DEMO_SECOND_PATIENT_ID,
    SECOND_DEMO_CLINICAL_FEATURES,
    seed_demo_data,
)
from app.main import app
from app.settings import _reset_backend_settings_for_tests
from app.utils.datetime import age_on_date


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Iterator[TestClient]:
    monkeypatch.setenv("BACKEND_DATABASE_URL", f"sqlite:///{tmp_path / 'test.sqlite3'}")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "clinician")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "password")
    _reset_backend_settings_for_tests()
    _reset_database_for_tests()
    with TestClient(app) as test_client:
        yield test_client
    _reset_backend_settings_for_tests()
    _reset_database_for_tests()


def _auth() -> tuple[str, str]:
    return ("clinician", "password")


def _patient_payload(sex_at_birth: int = 2) -> dict:
    return {
        "first_name": "Ada",
        "last_name": "Lovelace",
        "clinical_data": {
            "date_of_birth": "1985-12-10",
            "had_covid": True,
            "first_covid_date": "2022-03-14",
            "clinical_features": {
                "sex_at_birth": sex_at_birth,
                "phq9": 18,
                "duration_months": 8,
                "previous_failures": 1,
                "sleep_severity": 1,
                "substance_use": 0,
                "comorbid_anxiety": 1,
            },
            "genetics": {
                "available": True,
                "genes": {
                    "CYP2C19": {"allele1": "*1", "allele2": "*1"},
                    "CYP2D6": {"allele1": "*1", "allele2": "*1"},
                },
            },
            "proteomics": {"available": False},
        },
    }


def _create_patient(client: TestClient) -> dict:
    response = client.post("/api/patients", json=_patient_payload(), auth=_auth())
    assert response.status_code == 201
    return response.json()


def test_patient_endpoints_require_basic_auth(client: TestClient) -> None:
    response = client.post("/api/patients", json=_patient_payload())

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials."


def test_patient_aggregate_crud_and_config_defaults(client: TestClient) -> None:
    created = _create_patient(client)

    assert created["clinician_id"] == "clinician"
    assert created["clinical_data"]["had_covid"] is True
    assert created["clinical_data"]["first_covid_date"] == "2022-03-14"
    assert created["clinical_data"]["clinical_features"]["sex_at_birth"] == 2
    assert created["clinical_data"]["genetics"] == {
        "available": True,
        "genes": {
            "CYP2C19": {"allele1": "*1", "allele2": "*1"},
            "CYP2D6": {"allele1": "*1", "allele2": "*1"},
        },
    }

    list_response = client.get("/api/patients", auth=_auth())
    assert list_response.status_code == 200
    assert {patient["id"] for patient in list_response.json()} == {
        DEMO_PATIENT_ID,
        DEMO_SECOND_PATIENT_ID,
        created["id"],
    }

    update_response = client.patch(
        f"/api/patients/{created['id']}",
        json={"last_name": "Byron", "had_covid": False},
        auth=_auth(),
    )
    assert update_response.status_code == 200
    assert update_response.json()["last_name"] == "Byron"
    assert update_response.json()["clinical_data"]["had_covid"] is False
    assert update_response.json()["clinical_data"]["first_covid_date"] is None


def test_validates_first_covid_date_against_history_and_today(client: TestClient) -> None:
    optional_date = _patient_payload()
    optional_date["clinical_data"].pop("first_covid_date")
    response = client.post("/api/patients", json=optional_date, auth=_auth())
    assert response.status_code == 201
    assert response.json()["clinical_data"]["first_covid_date"] is None

    without_covid = _patient_payload()
    without_covid["clinical_data"]["had_covid"] = False
    without_covid["clinical_data"]["first_covid_date"] = "2022-03-14"
    response = client.post("/api/patients", json=without_covid, auth=_auth())
    assert response.status_code == 422
    assert "must be empty when had_covid is false" in response.json()["detail"]

    future = _patient_payload()
    future["clinical_data"]["first_covid_date"] = (
        date.today() + timedelta(days=1)
    ).isoformat()
    response = client.post("/api/patients", json=future, auth=_auth())
    assert response.status_code == 422
    assert "cannot be in the future" in response.json()["detail"]

    patient = _create_patient(client)
    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"had_covid": False, "first_covid_date": "2022-03-14"},
        auth=_auth(),
    )
    assert response.status_code == 400
    assert "must be empty when had_covid is false" in response.json()["detail"]

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={
            "had_covid": True,
            "first_covid_date": (date.today() + timedelta(days=1)).isoformat(),
        },
        auth=_auth(),
    )
    assert response.status_code == 400
    assert "cannot be in the future" in response.json()["detail"]

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"had_covid": False},
        auth=_auth(),
    )
    assert response.status_code == 200
    assert response.json()["clinical_data"]["first_covid_date"] is None

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"first_covid_date": "2021-01-01"},
        auth=_auth(),
    )
    assert response.status_code == 400
    assert "must be empty when had_covid is false" in response.json()["detail"]

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"had_covid": True, "first_covid_date": "2021-01-01"},
        auth=_auth(),
    )
    assert response.status_code == 200
    assert response.json()["clinical_data"]["first_covid_date"] == "2021-01-01"


def test_rejects_unknown_and_out_of_range_features(client: TestClient) -> None:
    unknown_payload = _patient_payload()
    unknown_payload["clinical_data"]["clinical_features"]["unknown"] = 1
    unknown_response = client.post("/api/patients", json=unknown_payload, auth=_auth())
    assert unknown_response.status_code == 422
    assert "Unknown clinical values" in unknown_response.json()["detail"]

    invalid_payload = _patient_payload()
    invalid_payload["clinical_data"]["clinical_features"]["previous_failures"] = 10
    invalid_response = client.post("/api/patients", json=invalid_payload, auth=_auth())
    assert invalid_response.status_code == 422
    assert "between 0 and 5" in invalid_response.json()["detail"]


def test_clinical_data_is_immutable(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"clinical_data": {"had_covid": True}},
        auth=_auth(),
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "extra_forbidden"


def test_startup_seeds_max_mustermann_once_with_canonical_clinical_features(
    client: TestClient,
) -> None:
    patient_response = client.get(f"/api/patients/{DEMO_PATIENT_ID}", auth=_auth())

    assert patient_response.status_code == 200
    body = patient_response.json()
    assert body["first_name"] == "Max"
    assert body["last_name"] == "Mustermann"
    assert body["clinical_data"]["had_covid"] is True
    assert body["clinical_data"]["first_covid_date"] == "2022-03-14"
    assert body["clinical_data"]["clinical_features"] == validate_patient_feature_values(
        {},
        include_defaults=True,
    )
    genetics = body["clinical_data"]["genetics"]
    assert genetics["available"] is True
    assert genetics["genes"]["CYP2C19"] == {"allele1": "*1", "allele2": "*2"}
    assert genetics["genes"]["CYP2D6"] == {"allele1": "*1", "allele2": "*1"}

    seed_demo_data()
    reseeded = client.get(f"/api/patients/{DEMO_PATIENT_ID}", auth=_auth())

    assert reseeded.status_code == 200
    assert reseeded.json()["clinical_data"]["genetics"] == genetics
    assert reseeded.json()["clinical_data"]["clinical_features"] == (
        body["clinical_data"]["clinical_features"]
    )
    assert client.get("/api/patients", auth=_auth()).status_code == 200


def test_startup_seeds_second_demo_patient_with_distinct_genetics(
    client: TestClient,
) -> None:
    response = client.get(f"/api/patients/{DEMO_SECOND_PATIENT_ID}", auth=_auth())

    assert response.status_code == 200
    body = response.json()
    assert (body["first_name"], body["last_name"]) == ("Erika", "Mustermann")
    assert body["clinical_data"]["had_covid"] is False
    assert body["clinical_data"]["first_covid_date"] is None
    assert body["clinical_data"]["clinical_features"] == validate_patient_feature_values(
        SECOND_DEMO_CLINICAL_FEATURES,
        include_defaults=True,
    )
    genetics = body["clinical_data"]["genetics"]
    assert genetics["genes"]["CYP2C19"] == {"allele1": "*2", "allele2": "*2"}
    assert genetics["genes"]["CYP2D6"] == {"allele1": "*1", "allele2": "*4"}


def test_demo_patients_receive_different_sertraline_guidance() -> None:
    from app.persistence.demo_data import DEMO_GENETICS, SECOND_DEMO_GENETICS
    from app.services import pgx_service

    def sertraline_recommendation(genetics: dict) -> str | None:
        cyp2c19 = genetics["genes"]["CYP2C19"]
        result = pgx_service.interpret(
            {"CYP2C19": (cyp2c19["allele1"], cyp2c19["allele2"])},
            ["sertraline"],
        )
        return result["drug_recommendations"][0]["recommendation"]

    max_recommendation = sertraline_recommendation(DEMO_GENETICS)
    erika_recommendation = sertraline_recommendation(SECOND_DEMO_GENETICS)

    assert max_recommendation is not None
    assert max_recommendation.startswith("Initiate therapy with recommended starting dose")
    assert "slower titration" in max_recommendation
    assert erika_recommendation is not None
    assert "50% reduction" in erika_recommendation


def test_patient_create_rejects_invalid_genetics(client: TestClient) -> None:
    payload = _patient_payload()
    payload["clinical_data"]["genetics"] = {
        "available": True,
        "genes": {"CYP2C19": {"allele1": "*1", "allele2": "*999"}},
    }

    response = client.post("/api/patients", json=payload, auth=_auth())

    assert response.status_code == 422
    assert "Unknown CYP2C19 allele" in response.json()["detail"]


def test_patch_genetics_replaces_diplotypes_and_persists(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}/genetics",
        json={
            "available": True,
            "genes": {"CYP2C19": {"allele1": "*1", "allele2": "*2"}},
        },
        auth=_auth(),
    )

    assert response.status_code == 200
    expected = {
        "available": True,
        "genes": {"CYP2C19": {"allele1": "*1", "allele2": "*2"}},
    }
    assert response.json()["clinical_data"]["genetics"] == expected
    persisted = client.get(f"/api/patients/{patient['id']}", auth=_auth())
    assert persisted.json()["clinical_data"]["genetics"] == expected


def test_patch_genetics_rejects_available_without_genes(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}/genetics",
        json={"available": True, "genes": {}},
        auth=_auth(),
    )

    assert response.status_code == 422
    assert "no gene diplotypes" in response.json()["detail"]


def test_patch_genetics_rejects_unknown_diplotype_fields(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}/genetics",
        json={"available": True, "genes": {"CYP2C19": {"allele1": "*1", "allele2": "*1", "extra": "*1"}}},
        auth=_auth(),
    )

    assert response.status_code == 422
    assert "Unknown CYP2C19 diplotype fields" in response.json()["detail"]


def test_deleting_patient_removes_patient(client: TestClient) -> None:
    patient = _create_patient(client)

    delete_response = client.delete(f"/api/patients/{patient['id']}", auth=_auth())
    assert delete_response.status_code == 204

    assert client.get(f"/api/patients/{patient['id']}", auth=_auth()).status_code == 404
    remaining = client.get("/api/patients", auth=_auth()).json()
    assert patient["id"] not in {entry["id"] for entry in remaining}


def test_age_is_derived_from_date_of_birth() -> None:
    assert age_on_date(date(2000, 9, 5), date(2026, 9, 4)) == 25
    assert age_on_date(date(2000, 9, 4), date(2026, 9, 4)) == 26
