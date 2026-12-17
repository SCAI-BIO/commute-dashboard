# COMMUTE Dashboard

[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)

COMMUTE Dashboard is a recommender system developed in the COMMUTE project (Comorbidity
Mechanisms Utilized in Healthcare):

https://commute-project.eu/

It helps general practitioners and other users identify
patients at elevated risk of neurodegenerative diseases (NDDs) after a COVID-19 infection using
individual characteristics, presents the assessment in an easy-to-understand way, and suggests
personalized recommendations such as lifestyle changes (for example, weight reduction or more
physical activity), cognitive-training apps, or referral to a medical specialist.

The dashboard is a fork of the PsychStrata CDSS (https://github.com/SCAI-BIO/psychstrata-dashboard/) and is designed to host a variable selection of risk-prediction models from COMMUTE
work package 3. Different models may predict different outcomes, and not every model needs to be
enabled in every deployment.

## Disclaimer 

This demo uses synthetic data for illustration purposes only. It is not a medical device and must not be used for clinical decisions.

## Project Structure

```text
├── backend/          
├── frontend/         
├── e2e/              # Playwright system tests against the compose stack
├── compose.yml       # Production-like local stack
├── compose.dev.yml   # Development override with live reload
└── .github/workflows
```

## Setup

Backend:

```bash
cd backend
uv sync
```

Frontend:

```bash
cd frontend
corepack enable
pnpm install
```

## Running Locally

Backend:

```bash
cd backend
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend:

```bash
cd frontend
VITE_API_BASE_URL=http://localhost:8000 pnpm dev
```

Authentication is configured in the backend. Set the backend env vars below to enable HTTP Basic Auth:

```bash
export BACKEND_BASIC_AUTH_USERNAME=dashboard-user
export BACKEND_BASIC_AUTH_PASSWORD=change-me
```

Open `http://localhost:5173` and sign in with the configured backend credentials (when enabled).

Full stack, production-like:

```bash
docker compose up --build
```

Access the frontend at `http://localhost:3000`. The backend is not published to
the host: nginx (production) or Vite (development) proxies `/api` requests to
the backend service over the internal Docker network.

Full stack, development with live reload:

```bash
docker compose -f compose.yml -f compose.dev.yml up --build
```

## Model Components

COMMUTE risk models are operator-supplied and **never committed to GitHub**. Only
`backend/models/README.md` is tracked; every other file under `backend/models/` is
gitignored. See [backend/models/README.md](backend/models/README.md) for the layout,
artifact policy, and licensing expectations.

- Add a component as `backend/models/<model-id>/` (for example
  `backend/models/my-model/model.pkl`) before building the backend image.
- `docker build` copies everything present in `backend/models/` to `/app/models` in the
  image, and providers resolve paths from the `models_dir` setting
  (`BACKEND_MODELS_DIR`). The development Compose override bind-mounts `./backend:/app`,
  so the same directory appears at `/app/models` without a rebuild.
- CI and release builds see only the README placeholder; no job downloads, mounts, or
  requires model artifacts, so CI and release images are model-free.
- Share a model-bearing backend image with collaborators via `docker save` /
  `docker load` or a registry push. Image size grows by the size of
  `backend/models/`, and artifact licensing is the operator's responsibility. The
  frontend image is unchanged and never contains model artifacts.

Build and share commands are in
[backend/README.md](backend/README.md#model-components).

## Tests

Backend:

```bash
cd backend
uv run pytest
```

Frontend:

```bash
cd frontend
pnpm test
```

System (Playwright end-to-end against the full compose stack):

```bash
cd e2e
pnpm install
npx playwright install --with-deps chromium
pnpm test
```

The system tests expect the stack to be running with Basic Auth enabled, e.g.:

```bash
BACKEND_BASIC_AUTH_USERNAME=e2e-user BACKEND_BASIC_AUTH_PASSWORD=e2e-pass docker compose up --build
E2E_BASE_URL=http://localhost:3000 pnpm test   # from the e2e directory
```

Override credentials with `E2E_AUTH_USERNAME` / `E2E_AUTH_PASSWORD`. The
Playwright HTML report is written to `e2e/playwright-report/`.

In CI (`.github/workflows/ci.yaml`) the system tests run in the same workflow
as the unit tests, but only once both the backend and frontend unit-test
suites are green — the job depends on them via `needs`.

## API

The backend exposes a REST API under `/api` (health, auth, features, patients,
treatment plans, prediction, explainability, t-SNE). The prediction endpoints
currently run an interim demonstration model for treatment-resistance risk; the
COMMUTE work package 3 models are not yet integrated. See
[backend/README.md](backend/README.md#rest-api) for endpoints, configuration,
and database behavior.

## License & Citation

This project is licensed under the [GNU General Public License, version 3 or later](LICENSE).
Please keep the notices in [NOTICE](NOTICE) with any redistributed copy or modified version.
Third-party components and data sources, including those used by the pharmacogenomics feature,
are listed with their license texts in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).


Questions, feedback, and collaboration inquiries are welcome — please open an issue on GitHub.
