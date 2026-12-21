# COMMUTE Dashboard Backend

FastAPI backend for the COMMUTE Dashboard demo. The default prediction route is
a synthetic NDD risk-difference demonstration model. It is a placeholder pending
the validated COMMUTE WP3 models.

**Disclaimer:** This demo uses synthetic data for illustration purposes only. It is not a medical device and must not be used for clinical decisions.

## Features

- FastAPI application entry point
- Health check endpoint
- Patient and treatment-plan persistence endpoints
- pytest test coverage
- uv-based dependency management
- Docker image for production-like runs

## Setup

```bash
uv sync
```

## Running Locally

Development server:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Access the API at `http://localhost:8000`.

Optional Basic Auth (recommended for deployed environments):

```bash
export BACKEND_BASIC_AUTH_USERNAME=dashboard-user
export BACKEND_BASIC_AUTH_PASSWORD=change-me
```

Optional database URL:

```bash
export BACKEND_DATABASE_URL=sqlite:///./db.sqlite3
```

If omitted, the backend uses a local SQLite database at `./db.sqlite3`.

Docker:

```bash
docker build -t commute-dashboard-backend .
docker run \
  -e BACKEND_BASIC_AUTH_USERNAME=dashboard-user \
  -e BACKEND_BASIC_AUTH_PASSWORD=change-me \
  -p 8000:8000 commute-dashboard-backend
```

## REST API

The backend exposes a small JSON API. Discovery and the standardized prediction
endpoints expose the synthetic COMMUTE NDD risk-difference demo as the default
route. The legacy treatment-resistance demo remains available through the
legacy `/api/features`, `/api/predict`, `/api/explain`, and `/api/tsne`
endpoints, but is hidden from discovery.

Public endpoints:

- `GET /api/health` - basic health check
- `GET /api/version` - deployed application release version
- `GET /api/auth/status` - whether backend Basic Auth is enabled
- `POST /api/auth/login` - credential check endpoint for the frontend login flow

Protected endpoints (require Basic Auth when configured):

- `GET /api/features`
- `POST /api/patients`
- `GET /api/patients`
- `GET /api/patients/{patient_id}`
- `PATCH /api/patients/{patient_id}`
- `GET /api/patients/{patient_id}/routes/{route_id}/inputs`
- `DELETE /api/patients/{patient_id}`
- `POST /api/patients/{patient_id}/treatment-plans`
- `GET /api/patients/{patient_id}/treatment-plans`
- `GET /api/treatment-plans/{treatment_plan_id}`
- `PATCH /api/treatment-plans/{treatment_plan_id}`
- `DELETE /api/treatment-plans/{treatment_plan_id}`
- `POST /api/treatment-plans/{treatment_plan_id}/predict`
- `POST /api/predict`
- `POST /api/explain`
- `GET /api/tsne`
- `GET /api/prediction-routes`
- `POST /api/prediction-routes/{route_id}/predict`
- `POST /api/prediction-routes/{route_id}/explain`

Example request:

```bash
curl -u dashboard-user:change-me http://localhost:8000/api/patients
```

## Authentication Configuration

Basic Auth is controlled entirely in the backend:

- `BACKEND_CONFIG_FILE` (optional path to a TOML file with shared backend settings)
- `BACKEND_BASIC_AUTH_USERNAME`
- `BACKEND_BASIC_AUTH_PASSWORD`

If both variables are omitted (or empty), authentication is disabled.
If only one variable is set, the API returns a misconfiguration error so deployment issues are visible.

Example `backend.toml`:

```toml
log_level = "INFO"
backend_cors_origins = ["http://localhost:3000"]
backend_basic_auth_username = "dashboard-user"
backend_basic_auth_password = "change-me"
model_artifact_path = "/models/model.pkl"
features_config_path = "/configs/features.json"
prediction_routes_config_path = "/configs/prediction_routes.json"
backend_database_url = "sqlite:///./db.sqlite3"
```

## Database Configuration

- `BACKEND_DATABASE_URL` (optional SQLAlchemy database URL)

The default is `sqlite:///./db.sqlite3`, which creates a local SQLite file in the backend working directory. Docker Compose uses `sqlite:////data/db.sqlite3` with a named volume so patient and treatment-plan data persist across container restarts.

Plain SQLAlchemy 2.0 maps three entities:

- `Patient` and its one-to-one `PatientClinicalData`
- `TreatmentPlan`, including medication and adherence values

Configured clinical, medication, and adherence values are stored as JSON objects and validated against the feature configuration. Patient updates can change the patient's name, date of birth, had_covid flag, and canonical clinical features; `PATCH /api/patients/{id}/genetics` updates the genetics object. Age is derived from date of birth when a persisted treatment plan is submitted for prediction. The current version stores only the latest assessment and treatment-plan state.

The current version supports one clinician. When Basic Auth is enabled, the configured username is stored as `clinician_id`; when auth is disabled for local development, records use `default-clinician`. Patient deletion cascades through clinical data and treatment plans.

At startup, the backend idempotently creates two demo patients for the configured clinician, each with three treatment plans: `Max Mustermann` (CYP2C19 `*1/*2`, CYP2D6 `*1/*1`) and `Erika Mustermann` (CYP2C19 `*2/*2`, a poor metabolizer that yields a reduced-dose sertraline recommendation; CYP2D6 `*1/*4`). Demo genetics are derived from the active genetics configuration, and existing valid demo genetics are preserved across restarts. Stable IDs prevent duplicate demo records.

This development-stage schema does not include migrations. `create_all` does not
alter existing tables, so recreate a local or named-volume `db.sqlite3` if it was
created before a patient-schema change (for example the migration from
`diagnosis` to `had_covid` plus the later optional `first_covid_date` column).

## Model Configuration

- `MODEL_ARTIFACT_PATH` (optional path to a pickled model artifact on disk)
- `BACKEND_MODELS_DIR` (optional directory with model components; defaults to the
  package-adjacent `backend/models` in a source checkout and `/app/models` in the image)
- `LLM_PROVIDER_URL` (optional LLM endpoint URL; defaults to Blablador at `https://api.blablador.fz-juelich.de/v1`)
- `LLM_PROVIDER_MODEL` (optional model name; defaults to `alias-fast`)
- `LLM_PROVIDER_KEY` (optional provider API key; required for hosted providers such as Blablador)

### Blablador

Blablador gives every model a non-billed budget, so the live demo does not depend
on a billed provider. Create the API token at
[`token.blablador.fz-juelich.de`](https://token.blablador.fz-juelich.de); it is
valid for at most 365 days. Locally the token usually lives in `~/.bashrc` as
`JSC_API_TOKEN`, so run the backend with:

```bash
export LLM_PROVIDER_KEY="$JSC_API_TOKEN"
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The default model is the stable alias `alias-fast` (GPT-OSS-120B). The
explanation prompt is a short JSON payload with a fixed output format, so latency
matters more than long reasoning: on the demo prompt `alias-fast` answered in
about 2-4 s, `alias-large` (Qwen3.8-Flash-Next) took about 12 s, and
`alias-qwen38-quick` up to 47 s while the shared GPU pool was busy. `alias-fast`
also has the most generous chat rate limit (60 requests/minute for external
keys). All output stayed grounded in the supplied PMIDs.

If `MODEL_ARTIFACT_PATH` is not set, the backend uses the existing synthetic model.
You can also set it in `BACKEND_CONFIG_FILE`. This setting is consumed by the
existing model loader wrapped by the demo provider; the provider registry core
does not depend on it.

The deployed release version is configured with `APP_VERSION`. Release Docker
builds set it from the GitHub release tag; local runs use `development` when it
is not set.

LLM explanations select a client strategy from the configured URL. Blablador
(`api.blablador.fz-juelich.de`) and FHGenie URLs share one OpenAI-compatible
Chat Completions client; its display name and request timeout are set per host
in `client_factory.py` (Blablador 90 s, FHGenie 60 s). OpenAI URLs use the
OpenAI Responses API client; localhost URLs use the Ollama client and default
to `/api/chat`. The secret is optional for local Ollama use.

## Model Components

Model components are operator-supplied artifacts that are baked into the backend image.
They are never committed to GitHub. The directory layout, artifact policy, and licensing
expectations are documented in [`models/README.md`](models/README.md).

To add a component, create `backend/models/<model-id>/` and place its artifacts there,
for example `backend/models/my-model/model.pkl`. Only `backend/models/README.md` is
tracked; everything else under `backend/models/` is gitignored. Providers resolve
artifact paths from the `models_dir` setting (`BACKEND_MODELS_DIR`), which is
`backend/models` in a source checkout and **`/app/models`** in the image.

`docker build` copies everything present in `backend/models/` to `/app/models`, so the
files must exist locally before the build. Compose development mounts `./backend:/app`,
which exposes the same directory at `/app/models` without rebuilding. CI and release
builds see only `backend/models/README.md`: no job downloads, mounts, or requires model
artifacts, so CI and release images are model-free.

Build and share a model-bearing image:

```bash
mkdir -p backend/models/my-model
cp /path/to/trusted/model.pkl backend/models/my-model/
docker build -t commute-dashboard-backend:my-model ./backend
docker run --rm commute-dashboard-backend:my-model \
  python -c "from pathlib import Path; print(sorted(p.name for p in Path('/app/models').iterdir()))"

# Share as an archive ...
docker save commute-dashboard-backend:my-model -o backend-my-model.tar
docker load -i backend-my-model.tar

# ... or through a registry both parties can access
docker tag commute-dashboard-backend:my-model <registry>/commute-dashboard-backend:my-model
docker push <registry>/commute-dashboard-backend:my-model
```

The image grows by the size of `backend/models/`, and every tag carries its own copy.
Check the license and redistribution rights of every artifact before sharing the image.
Pickle artifacts execute arbitrary code when loaded: treat them as trusted operator
input, and never let API request data select artifact paths. The frontend image is
unchanged and never contains model artifacts.

## Feature Configuration

- `FEATURES_CONFIG_PATH` (optional path to a grouped JSON feature file)

If `FEATURES_CONFIG_PATH` is not set, the backend uses the built-in feature definitions from `app/defaults/feature_definitions.json`.
You can also set it in `BACKEND_CONFIG_FILE`.

The configuration contains `clinical`, `medications`, `adherence`, and an explicit `model_feature_order`. Each feature uses `dtype` to distinguish numeric and categorical values. The merged feature API remains available to the frontend, while `feature_groups` exposes the domain grouping. The default `sex_at_birth` feature supports Male, Female, and Other; synthetic data uses a 49%/49%/2% distribution.

## Prediction Routes and Providers

Prediction routes are supplied by code-level **providers**. Config selects a
registered provider id and passes an opaque, provider-specific JSON object that
the provider validates. Config can never import modules, reference arbitrary
Python paths, or execute code. The core knows nothing about pickle, SHAP,
scikit-learn, IsolationForest, or how many models a route uses internally.

- `PREDICTION_ROUTES_CONFIG_PATH` (optional path to a prediction route JSON file)

If unset, the built-in demo route config at
`app/defaults/prediction_routes.json` is used. Invalid configs, unknown
providers, provider-rejected configs, duplicate route ids, and invalid
descriptors fail application startup with an actionable error.

### Route configuration

```json
{
  "legacy_route_id": "treatment-resistance-demo",
  "routes": [
    {
      "id": "commute-ndd-demo",
      "label": "NDD risk difference (demo)",
      "description": "Synthetic in-process demonstration of an estimated NDD risk difference; not a validated model or causal estimate.",
      "enabled": true,
      "discoverable": true,
      "default": true,
      "provider": "commute_ndd",
      "config": {
        "feature_set": "commute_ndd",
        "n_samples": 800,
        "n_estimators": 100,
        "random_state": 42,
        "contamination": 0.05
      },
      "patient_inputs": {},
      "patient_input_defaults": true,
      "rate_limits": { "predict": "30/minute", "explain": "10/minute; 100/day" }
    },
    {
      "id": "treatment-resistance-demo",
      "label": "Treatment resistance (demo)",
      "description": "Synthetic treatment-resistance classifier.",
      "enabled": true,
      "discoverable": false,
      "default": false,
      "provider": "inprocess_demo",
      "config": {},
      "patient_inputs": {
        "sertraline_mg": { "kind": "default", "value": 100 },
        "quetiapine_mg": { "kind": "default", "value": 0 },
        "lithium_mg": { "kind": "default", "value": 0 },
        "adherence_pct": { "kind": "default", "value": 80 },
        "early_improvement": { "kind": "default", "value": 0 },
        "side_effects": { "kind": "default", "value": 1 }
      },
      "rate_limits": { "predict": "30/minute", "explain": "10/minute; 100/day" }
    }
  ]
}
```

The COMMUTE route is the configured demo default because it sets
`default: true` and appears first; the registry does not hard-code a route id.
It declares patient inputs so it is usable from the patient-centric frontend:
an empty `patient_inputs` object opts in and uses identity matching against the
canonical patient catalog (`age` is derived from `date_of_birth`).
`patient_input_defaults: true` lets a route use each feature's declared default
when the patient has no stored value, so the defaults shown in the profile are
acceptable without editing every field. The fallback keeps the original source
metadata and adds `default_applied: true` and the applied `value` in
`inputs.sources`; it is never written to the patient record. The legacy route
keeps its existing mapping and remains buildable and predictable through
`legacy_route_id`, but `discoverable: false` hides it from
`GET /api/prediction-routes`. Its medication/adherence features use explicit
`default` sources because the canonical patient catalog deliberately excludes
treatment-plan fields.

Rules:

- At most one route may set `default: true`; it must be enabled and discoverable.
  If no route is marked, the first enabled, discoverable route is the default.
- `discoverable: false` keeps a route buildable and predictable but hides it from
  discovery (used for legacy adapters).
- `patient_input_defaults: true` opts a patient-centric route into using its
  feature defaults for unrecorded patient values without persisting them.
- Each route has its own features, output descriptors, provider config, and
  rate-limit metadata. `slowapi` limits are static at decoration time; the
  current defaults are applied to the generic endpoints, while `rate_limits` is
  validated and exposed as discovery metadata.
- `legacy_route_id` selects the route adapted by the legacy `/api/features`,
  `/api/predict`, `/api/explain`, and `/api/tsne` endpoints. If that route is
  absent or disabled, those endpoints return 404. No route id is hard-coded in
  HTTP handlers.

### Provider API

A provider is registered by id in code and builds a route from its config:

```python
class RouteProvider(Protocol):
    provider_id: str

    def validate_config(self, config: dict) -> None: ...

    def build(self, route_config: RouteConfig) -> PredictionRoute: ...
```

A built route exposes a `RouteDescriptor` (feature schemas, output descriptors,
disclaimer, optional model metadata) and:

```python
route.descriptor
route.predict(values) -> list[OutputBlock]
route.explain(values) -> list[OutputBlock]   # optional
route.model_metadata() -> dict               # optional
```

The legacy demo provider `InProcessDemoProvider`
(`provider_id = "inprocess_demo"`) wraps the existing synthetic model/service to
preserve current behavior. It keeps using the legacy model loader and now backs
only the hidden legacy route. Legacy shapes are produced by optional
`legacy_features`, `legacy_predict`, `legacy_explain`, and `legacy_tsne`
adapter methods.

The COMMUTE demo provider `CommuteNddProvider` (`provider_id = "commute_ndd"`)
builds the route-scoped NDD feature schema from
`app/defaults/commute_feature_definitions.json`, selected by the route config's
`feature_set` key. It fits or retrieves the cached synthetic in-process model on
first use. Providers can opt into the reusable component loaders below.

To add a provider:

1. Implement `validate_config` and `build` in a class with a unique
   `provider_id`.
2. Register it in `app/predictions/providers.py` (or in the default provider
   registry) before the route registry is built.
3. Add a route entry that selects the provider id and passes its config.
4. Add tests for config validation, descriptors, and required/optional outputs.

Providers may cache loaded models/artifacts, but predictions are stateless with
respect to feature values: every request recomputes from the submitted values,
echoes them in `features`, and keeps no per-route form state or prediction
cache.

### Component loading

Routes that need artifacts use `app.predictions.loaders` and
`app.predictions.components`. Loading is a registry of code-level loaders, not
a pickle-only API: the route core knows nothing about model formats, and a
provider can add an in-process factory, a remote client, an ONNX/joblib
adapter, or a database-backed loader without changing the core.

A loader implements:

```python
class ComponentLoader(Protocol):
    loader_id: str

    def validate(self, config: dict) -> None: ...  # cheap config checks only
    def load(self, config: dict) -> Any: ...       # may be expensive
```

Register loaders in code and select them by id. Route config can only name a
registered loader; it can never import a module or run arbitrary code:

```python
from app.predictions.loaders import register_loader

register_loader("factory", InProcessFactoryLoader())
```

The built-in `pickle` loader is registered by default. Providers describe the
components a route needs with provider-owned descriptors. `required` defaults
to `true`:

```json
{
  "id": "primary-model",
  "role": "model",
  "loader": "pickle",
  "required": true,
  "config": { "path": "/models/model.pkl", "interface": "PredictionModel" }
}
```

The provider parses its own descriptors and calls a `ComponentRegistry`; the
route core never sees them:

```python
from app.predictions.components import ComponentRegistry

components = ComponentRegistry(
    route_config.config["components"],
    route_id=route_config.id,
)
model = components.require("primary-model")   # raises ComponentLoadError
explainer = components.get("explainer")       # None when an optional component failed
```

Semantics:

- Duplicate component ids, unknown loader ids, and invalid loader configs make
  the route's build raise `ComponentLoadError`.
- A failing **required** component raises `ComponentLoadError`. The route
  registry marks only that route unavailable: it is omitted from discovery and
  its predict/explain endpoints return 404, while other routes continue to
  build and serve.
- A failing **optional** component (`"required": false`) is recorded as
  unavailable. `ComponentRegistry.get` returns `None` so the provider omits the
  corresponding optional output, but the route remains available. Required
  output descriptors are still enforced.
- Non-component provider/configuration errors keep the existing fail-fast
  startup behavior.
- Loads are lazy and cached per component, thread-safe under concurrent first
  use, and resettable for tests (`ComponentRegistry.reset()`,
  `_reset_loader_registry_for_tests()`). Errors include the route id, component
  id, loader id, and the loader's `path`/config key.

Optional duck-typed interfaces live in `app.predictions.interfaces`:
`PredictionModel` (`predict_proba`), `ShapExplainer` (`get_shap_values`), and
`AnomalyDetector` (`predict`). They are structural and opt-in; a loader checks
one only when the descriptor config names it (`"interface": "PredictionModel"`).
The loader core does not import SHAP, scikit-learn, or IsolationForest.

The `pickle` loader config accepts `path` and optional `interface`. Results are
cached by resolved path plus file mtime/size. **Pickle artifacts execute
arbitrary code when opened.** Treat paths as trusted operator configuration
only; never accept an artifact path from an API request or other untrusted
input.

### Response envelope

Every prediction/explain call returns one versioned envelope:

```json
{
  "schema_version": "1",
  "route_id": "treatment-resistance-demo",
  "features": { "age": 40, "phq9": 18 },
  "outputs": [
    {
      "type": "classification",
      "id": "prediction",
      "label": "Prediction",
      "value": { "label": "Responsive", "score": 0.23 },
      "metadata": {}
    }
  ],
  "model": {},
  "disclaimer": "…",
  "warnings": []
}
```

Each output block is `{ type, id, label, value, metadata }`. Unknown output
types, undeclared output ids, duplicate ids, and missing required outputs are
rejected with a clear server error instead of returning a malformed envelope.

### Closed output-type registry (v1)

New types require a central schema/version change; providers cannot invent
ad-hoc types. Required core fields are validated, unknown `value`/`metadata`
fields are preserved, and optional fields may be omitted. The exact field set
inside each type is **provisional**: later route issues may add, rename, or
remove fields. Additive changes preserve unknown fields; breaking changes bump
`schema_version` and are coordinated with the frontend.

| Type | v1 `value` convention |
| --- | --- |
| `classification` | Object with `label`, `score`; optional `classes`/details. |
| `regression` | Object with `value`; optional `unit`, `interval`. |
| `score` | Object with at least one finite named scalar; optional `range`. |
| `shap` | Array of per-feature contribution entries. |
| `text_explanation` | Markdown string. |
| `embedding` | Object with `points` or `coordinates`. |
| `anomaly` | Boolean. |
| `table` | `{ "columns": [...], "rows": [...] }`. |
| `cif_curve` | `{ time, values, lower?, upper?, unit? }`. |
| `counterfactual_cif_curve` | Same shape as `cif_curve`. |
| `ite` | `{ estimate, time?, difference?, lower?, upper?, unit? }`. |
| `json` | Arbitrary JSON-serializable fallback. |

CIF/ITE validation:

- `time` and `values` are required for CIF curves; optional `lower`/`upper`
  arrays must have the same length.
- `ite.estimate` is required. `time` and `difference` are optional but must be
  supplied together with equal length (time-varying difference curve).
- Optional ITE confidence intervals may be scalars or arrays; arrays must match
  the time/difference length when present.
- All numeric values must be finite.

A route declares any subset of these as required or optional. Required outputs
must appear on every successful prediction; optional outputs may be omitted.
A route may use separate internal models for factual and counterfactual curves,
and a binary-outcome route may return a scalar `ite` without CIF curves.

### Feature schemas and presentation hints

Providers supply route-specific feature schemas using the standard shape:

```json
{
  "id": "age",
  "label": "Age",
  "dtype": "numeric",
  "default": 50,
  "category": "demographics",
  "min": 18,
  "max": 90,
  "step": 1,
  "widget": "slider",
  "unit": "years",
  "help": "Age in years"
}
```

`widget` (`slider`, `number`, or `select`), `unit`, and `help` are optional
presentation hints. The core validates ids and consistency, maps legacy numeric
features to `slider` and categorical features to `select`, and passes hints
through discovery unchanged; the frontend decides how to render them. There is
no global feature catalog or `model_feature_order` in the core.

`required` (default `true`) is a patient-input resolution hint. It does not
change `/predict`: every route feature value is still supplied explicitly in the
request so the existing `/predict` contract is unchanged.

### Patient feature catalog

`app/defaults/patient_feature_catalog.json` is the canonical catalog for patient
data. Each entry has a stable `id`, `label`, `dtype` (`numeric`, `categorical`,
`date`, or `string`), `category`, `storage`, defaults, bounds/options, and
optional `widget`/`unit`/`help` presentation hints.
`storage` is one of:

- `clinical_feature` - stored in `clinical_data.clinical_features` (for example
  `phq9`, `bmi`).
- `demographic` - stored in its own patient column (`date_of_birth`). The patient
  record also has a `had_covid` boolean and an optional `first_covid_date` for
  COVID-19 history; both are patient-record attributes and are not route inputs,
  so they are not part of the route-input feature catalog.
- `derived` - computed on demand and never stored (`age` from `date_of_birth`).
  Sending `age` in a patient update is rejected; it is not duplicated as a
  stored feature.

The catalog covers the legacy clinical patient features and the canonical
features used by patient-centric COMMUTE routes, including demographics,
comorbidities, and lifestyle. It deliberately excludes treatment-plan fields.
The COMMUTE route's two COVID-19 exposure columns are internal synthetic-model
assumptions and are not patient-facing inputs. Treatment plans are legacy-only
and are **not** a patient input source for new routes; this issue does not change
treatment-plan endpoints or persistence.

### Patient updates

`PATCH /api/patients/{patient_id}` updates names, the required demographics, the
patient-level COVID-19 history fields, and canonical clinical features:

```json
{
  "last_name": "Byron",
  "date_of_birth": "1985-12-10",
  "had_covid": true,
  "first_covid_date": "2022-03-14",
  "clinical_features": {
    "bmi": 27.5
  }
}
```

`clinical_features` is a partial merge: provided values are validated and
merged into the stored canonical values. Unknown ids, wrong types, out-of-range
numbers, invalid categorical options, derived values, and demographic ids inside
`clinical_features` return HTTP 400. Patient create keeps its existing behavior
and status codes, including legacy clinical defaults.

`first_covid_date` is optional when `had_covid` is true and is validated as a
past-or-today date. A future date is rejected. When `had_covid` is false, the
date must be empty; a non-empty date is rejected, and setting `had_covid` false
clears any stored date. These are patient-record fields only and do not alter the
COMMUTE route's fixed modeled exposure or counterfactual.

### Patient route inputs and mapping

A patient-centric route maps its model-facing feature ids to canonical patient
sources with an optional `patient_inputs` object in its route configuration.
The default is identity matching by feature id. An empty object opts in and uses
identity matching; explicit entries handle aliases, subsets, and derivations:

```json
{
  "id": "commute-ndd-demo",
  "label": "NDD risk difference (demo)",
  "provider": "commute_ndd",
  "patient_inputs": {},
  "patient_input_defaults": true
}
```

The built-in COMMUTE route uses this identity mapping: every route feature id
matches its canonical patient catalog id, and `age` is resolved through the
catalog's derived `date_of_birth` source. No treatment-plan field appears in the
route schema or its mapping.

Source kinds:

- `patient_feature` with `id`: read that canonical patient value.
- `derived` with `from` and `transform`: compute a value (currently `age` from a
  date source).
- `default` with `value`: an explicit constant for a route feature. This is the
  only way a required feature may avoid a patient source.
- Route-level `patient_input_defaults: true`: when a patient value is absent,
  fall back to the feature's own declared default. This is a route opt-in and
  does not change the default behavior of other routes.

A provider may instead expose `patient_input_mapping` on the built route, or a
`patient_input_resolver` object with `mapping` and
`resolve(patient) -> dict`, or a `resolve_patient_inputs(patient)` method. Code
resolvers are for transformations that cannot be expressed declaratively; they
still declare mapping metadata so build-time validation can run. Configuration
`patient_inputs` wins over provider defaults. Routers without any of these
declarations keep their existing behavior and are not patient-centric. The
built-in demo route opts in with identity clinical mappings plus explicit
default sources for its legacy medication/adherence features, so the
patient-centric flow can demonstrate real outputs without making treatment
plans a patient input source.

Mappings are validated when the route registry builds the route. Mapped route
features must exist, canonical sources must exist, numeric bounds and
categorical options must be compatible, and every required route feature must
have a source or explicit default. An invalid mapping makes only that route
unavailable: it is omitted from discovery and its predict/explain/input
endpoints return 404 with an actionable error naming the route and feature.

`GET /api/patients/{patient_id}/routes/{route_id}/inputs` resolves a route's
inputs from the selected patient. It preserves Basic Auth and clinician patient
scoping and is read-only: it never updates the patient. Response shape:

```json
{
  "route_id": "commute-ndd-demo",
  "patient_id": "f7c1...",
  "values": {
    "sex_at_birth": 1,
    "bmi": 27.5,
    "age": 41
  },
  "missing": [
    {"feature_id": "sleep_hours", "label": "Sleep duration", "required": true}
  ],
  "sources": {
    "sex_at_birth": {"kind": "patient_feature", "id": "sex_at_birth"},
    "bmi": {"kind": "patient_feature", "id": "bmi"},
    "age": {"kind": "derived", "from": "date_of_birth", "transform": "age"}
  }
}
```

`values` contains only the route's own feature ids, so a route that uses a
subset resolves only that subset. The COMMUTE route's two COVID-19 exposure
columns are not route features and therefore never appear here. `missing` lists
every unresolved feature with its label and required flag. Required missing
inputs are reported unless the route opts into route-level
`patient_input_defaults`; only an explicit `default` source or that opt-in is
used.

### Discovery contract

`GET /api/prediction-routes` returns every enabled, discoverable route:

```json
{
  "schema_version": "1",
  "default_route_id": "commute-ndd-demo",
  "routes": [
    {
      "id": "commute-ndd-demo",
      "label": "NDD risk difference (demo)",
      "description": "Synthetic in-process demonstration…",
      "provider": "commute_ndd",
      "order": 0,
      "default": true,
      "schema_version": "1",
      "features": [ … ],
      "outputs": [
        { "type": "classification", "id": "risk_difference", "label": "Estimated NDD risk difference", "required": true },
        { "type": "shap", "id": "shap", "label": "Risk-difference feature contributions", "required": true },
        { "type": "anomaly", "id": "anomaly", "label": "Anomaly flag (yes/no)", "required": true },
        { "type": "text_explanation", "id": "explanation", "label": "Explanation", "required": false }
      ],
      "endpoints": {
        "predict": "/api/prediction-routes/commute-ndd-demo/predict",
        "explain": "/api/prediction-routes/commute-ndd-demo/explain"
      },
      "rate_limits": { "predict": "30/minute", "explain": "10/minute; 100/day" },
      "supports_explain": true
    }
  ]
}
```

The hidden legacy route is absent from `routes`; `default_route_id` is still
determined by the configured `default` flag (with first-discoverable fallback),
not by a hard-coded route id.

`POST /api/prediction-routes/{route_id}/predict` and `.../explain` accept either
`{"features": { ... }}` or a bare feature object and return the envelope above.

## COMMUTE NDD risk-difference demo route

The built-in default route is `commute-ndd-demo` (`provider: commute_ndd`,
label `NDD risk difference (demo)`). It is a **demonstration placeholder**, not
a validated COMMUTE WP3 model and not a validated causal estimate. Future real
prediction routes, including the COMMUTE WP3 models, register alongside or
instead of it through the same configuration mechanism.

### Synthetic data and model

- `app/defaults/commute_ndd_data.py` generates a deterministic synthetic
  cohort. A fixed `random_state` reproduces the same rows and target; the
  documented logistic target gives plausible directions without using real
  patient data.
- `app/defaults/commute_ndd_model.py` fits a small
  `RandomForestClassifier`, exposes `feature_cols`, `predict_proba`,
  `get_shap_values`, `is_anomaly`, and a counterfactual prediction method, and
  caches the fitted model lazily behind a lock.
- An `IsolationForest` with a documented `contamination` is fitted on the
  held-out synthetic test split. `is_anomaly(profile)` returns `True` when the
  detector predicts `-1` (yes) and `False` otherwise (no).
- The model can compute SHAP for both the modeled-exposure and not-exposed rows
  with one explainer/background; their per-feature difference sums to the risk
  difference within the documented tolerance (`1e-4`). The public feature
  contribution output uses the per-feature contrast
  (`shap_with_covid - shap_without_covid`) for the clinical features, so the
  displayed chart explains contributions to the estimated risk difference. The
  two fixed exposure features are omitted from the chart because they are not
  patient-settable; they account for the remainder of the risk difference, and
  the classification block is the authoritative total.
- The route config accepts `feature_set` (`commute_ndd`), `n_samples`,
  `n_estimators`, `random_state`, and `contamination`. Tests and deployments can
  inject smaller sizes without code changes.
- The route-scoped catalog lives in
  `app/defaults/commute_feature_definitions.json`. It lists only patient-facing
  route inputs; the two COVID-19 exposure columns remain internal model
  assumptions. It does not modify the legacy `feature_definitions.json`, the
  global `model_feature_order`, patient persistence, or legacy feature loaders.
  The category type now also accepts `demographics`, `covid`, `comorbidities`,
  and `lifestyle`.

### Risk-difference semantics

The route does not accept patient-reported COVID-19 severity or months since
infection. For every patient it evaluates a documented fixed modeled exposure
(severity `3 = Severe/hospitalized`, 12 months ago) against the not-exposed
baseline:

```text
risk_with_covid    = model.predict_proba(profile with
                      covid_infection_severity = 3 and months_since_covid = 12)
risk_without_covid = model.predict_proba(profile with
                      covid_infection_severity = 0 and months_since_covid = 0)
risk_difference    = risk_with_covid - risk_without_covid
```

Both risks come from the **same** fitted model; only the two internal COVID-19
features change. The fixed exposure is a demo assumption, not patient-reported
severity, and the counterfactual is computed even when the patient's
`had_covid` flag is false. The classification label thresholds are:

- `risk_difference > 0.005` → `Increased risk`
- `risk_difference < -0.005` → `Decreased risk`
- otherwise → `No meaningful change`

This is a model-based comparison for demonstration. It is not a validated
causal estimate and must not be read as evidence that COVID-19 causes a
neurodegenerative disease.

### Inputs

The route declares these 14 patient-facing features, validated against the
route-scoped catalog and the route feature list. Unknown or missing values
return HTTP 400 naming them. The two COVID-19 exposure columns are deliberately
not accepted: sending either returns HTTP 400 as an unknown feature.

| Category | Features |
| --- | --- |
| demographics | `age` (18-100), `sex_at_birth` (0 Male, 1 Female, 2 Other) |
| comorbidities | `diabetes`, `hypertension`, `cardiovascular_disease`, `chronic_kidney_disease`, `immunosuppression` (0/1) |
| lifestyle | `bmi` (15-50), `physical_activity_minutes_per_week` (0-600), `smoking_status` (0 Never, 1 Former, 2 Current), `alcohol_units_per_week` (0-40), `diet_quality` (0 Poor, 1 Average, 2 Good), `cognitive_activity` (0 Low, 1 Moderate, 2 High), `sleep_hours` (3-12) |

`sex_at_birth` uses the canonical patient catalog coding. The route declares
`patient_inputs` and resolves all inputs from the canonical patient feature
catalog through the patient-input bridge (identity matching, with `age` derived
from `date_of_birth`). `patient_input_defaults: true` fills any unrecorded
feature from this route catalog's default, so the profile defaults produce a
valid prediction without editing every field. The patient-level `had_covid` and
`first_covid_date` fields are shown in the profile and list but are not route
inputs and do not gate or parameterize the counterfactual. It never reads a
treatment plan.

### Outputs

- `classification` (`id: risk_difference`) contains at least `score`, `label`,
  `risk_with_covid`, `risk_without_covid`, `risk_difference`, and `direction`.
  Its metadata and value also describe the counterfactual and thresholds.
- `shap` (`id: shap`, label `Risk-difference feature contributions`) contains
  only the 14 patient-facing clinical features. Each entry has the patient's
  `selected_value`, its formatted label, the per-feature SHAP contrast
  (`shap_with_covid - shap_without_covid`) as `shap_value`, plus the two
  component values, `abs_shap_value`, and `direction`, sorted by absolute
  contribution to the estimated NDD risk difference. `direction=raises` means
  the feature increases that difference; `direction=lowers` means it decreases
  it. The two exposure columns
  are excluded entirely and are listed in metadata `excluded_features`; they
  are not chart entries or independent predictors. Metadata declares the
  risk-difference contrast basis and states that the omitted fixed exposure
  features account for the remainder of the risk difference. The classification
  block remains the authoritative total; the displayed clinical entries do not
  reconcile it by themselves.
- `anomaly` (`id: anomaly`) is a boolean yes/no value with metadata naming the
  detector, contamination, and the explicit yes/no answer.
- `text_explanation` (`id: explanation`) is returned only by `/explain`. The
  NDD prompt is grounded in the risk difference and the risk-difference feature
  contributions, states that the omitted fixed exposure features account for
  the remainder, omits treatment-resistance/depression framing, invents no
  PMIDs or clinical claims, and states that the output is model-derived, a
  demo, and not medical advice.
  `/predict` still works when the LLM is unavailable; `/explain` returns the
  existing clear 502 error. The existing explain daily cap still applies.

Example request:

```bash
curl -X POST http://localhost:8000/api/prediction-routes/commute-ndd-demo/predict \
  -H 'Content-Type: application/json' \
  -d '{"features": {"age": 62, "sex_at_birth": 1, "diabetes": 1,
       "hypertension": 1, "cardiovascular_disease": 0,
       "chronic_kidney_disease": 0, "immunosuppression": 0, "bmi": 29.5,
       "physical_activity_minutes_per_week": 60, "smoking_status": 1,
       "alcohol_units_per_week": 4, "diet_quality": 1,
       "cognitive_activity": 1, "sleep_hours": 6.5}}'
```

The legacy `treatment-resistance-demo` route remains enabled,
`discoverable: false`, and pinned through `legacy_route_id`. Its
`/api/features`, `/api/predict`, `/api/explain`, and `/api/tsne` responses keep
their existing shapes and behavior, and its merged patient-input mapping is
unchanged.

**Disclaimer:** the NDD risk-difference demo uses synthetic data and an
in-process placeholder model for illustration only. It is not a medical device
and must not be used for diagnosis, prognosis, or treatment decisions.

## Genetics Configuration

- `GENETICS_CONFIG_PATH` (optional path to a genetics JSON file)

If `GENETICS_CONFIG_PATH` is not set, the backend uses the built-in gene and drug definitions from `app/defaults/genetics_definitions.json`.
You can also set it in `BACKEND_CONFIG_FILE`.

```json
{
  "genes": [
    { "id": "CYP2C19", "label": "CYP2C19", "common_alleles": ["*1", "*2", "*3"] }
  ],
  "drugs": [
    { "id": "sertraline", "label": "Sertraline" }
  ]
}
```

Configured genes drive the intake form, patient genetics validation, and interpretation. Gene ids and common alleles must be supported by pypgx; the default configured drugs are covered by bundled CPIC recommendations. The configuration is validated during application startup, so invalid entries fail fast with a clear error.

Recommendation text is reproduced verbatim from the bundled CPIC snapshot in `app/defaults/cpic_recommendations.json`. Each recommendation includes its CPIC id and classification, and the API response includes the CPIC source URL and retrieval date. CPIC guidance describes recommended starting doses at therapy initiation; it is not advice to adjust an existing dose, and the backend does not call CPIC at runtime. To refresh the snapshot, fetch the recommendations for the configured drugs from the CPIC API and update the snapshot's `recommendations` and `retrieved_at` fields. Drugs from a custom configuration that are absent from the snapshot are reported as having no bundled CPIC recommendation.

## Tests

```bash
uv run pytest
```
