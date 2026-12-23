# COMMUTE Dashboard Backend

FastAPI backend for the COMMUTE Dashboard demo. The default prediction route is
a synthetic NDD risk demonstration model using the canonical PREDICTOM-aligned
patient feature set. It is a placeholder pending the validated COMMUTE WP3
models.

**Disclaimer:** This demo uses synthetic data for illustration purposes only. It is not a medical device and must not be used for clinical decisions.

## Features

- FastAPI application entry point
- Health check endpoint
- Patient persistence and CRUD endpoints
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
endpoints expose the configured prediction routes, including the synthetic
COMMUTE NDD risk demo as the default route.

Public endpoints:

- `GET /api/health` - basic health check
- `GET /api/version` - deployed application release version
- `GET /api/auth/status` - whether backend Basic Auth is enabled
- `POST /api/auth/login` - credential check endpoint for the frontend login flow

Protected endpoints (require Basic Auth when configured):

- `POST /api/patients`
- `GET /api/patients`
- `GET /api/patients/{patient_id}`
- `PATCH /api/patients/{patient_id}`
- `GET /api/patients/{patient_id}/routes/{route_id}/inputs`
- `PATCH /api/patients/{patient_id}/genetics`
- `DELETE /api/patients/{patient_id}`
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
prediction_routes_config_path = "/configs/prediction_routes.json"
genetics_config_path = "/configs/genetics.json"
backend_database_url = "sqlite:///./db.sqlite3"
```

## Database Configuration

- `BACKEND_DATABASE_URL` (optional SQLAlchemy database URL)

The default is `sqlite:///./db.sqlite3`, which creates a local SQLite file in the backend working directory. Docker Compose uses `sqlite:////data/db.sqlite3` with a named volume so patient data persists across container restarts.

Plain SQLAlchemy 2.0 maps two entities:

- `Patient` and its one-to-one `PatientClinicalData`

Configured clinical values are stored as JSON objects and validated against the canonical patient feature catalog. Patient updates can change the patient's name, date of birth, had_covid flag, and canonical clinical features; `PATCH /api/patients/{id}/genetics` updates the genetics object. Age is derived from date of birth when a patient's route inputs are resolved.

The current version supports one clinician. When Basic Auth is enabled, the configured username is stored as `clinician_id`; when auth is disabled for local development, records use `default-clinician`. Patient deletion cascades through clinical data.

At startup, the backend idempotently creates two demo patients for the configured clinician: `Max Mustermann` and `Erika Mustermann`. Demo genetics are derived from the active genetics configuration, and existing valid demo genetics are preserved across restarts. Demo clinical features are validated and seeded through the canonical patient feature catalog. Stable IDs prevent duplicate demo records.

This development-stage schema does not include migrations. `create_all` does not
alter existing tables, so recreate a local or named-volume `db.sqlite3` if it was
created before a patient-schema change (for example the migration from
`diagnosis` to `had_covid` plus the later optional `first_covid_date` column).

## Model Configuration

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
keys). All output stayed grounded in the supplied payload.

Model artifacts are resolved by providers from `BACKEND_MODELS_DIR` and are never
loaded through a global model path. The provider registry core does not depend on
a specific model format.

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
  "routes": [
    {
      "id": "commute-ndd-demo",
      "label": "NDD risk (demo)",
      "description": "Synthetic in-process demonstration of an estimated NDD risk using the canonical patient feature set; not a validated clinical model.",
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
    }
  ]
}
```

The COMMUTE route is the configured demo default because it sets
`default: true`; the registry does not hard-code a route id. It declares patient
inputs so it is usable from the patient-centric frontend: an empty
`patient_inputs` object opts in and uses identity matching against the canonical
patient catalog (`age` is derived from `date_of_birth`).
`patient_input_defaults: true` lets a route use each feature's declared default
when the patient has no stored value, so the defaults shown in the profile are
acceptable without editing every field. The fallback keeps the original source
metadata and adds `default_applied: true` and the applied `value` in
`inputs.sources`; it is never written to the patient record.

Rules:

- At most one route may set `default: true`; it must be enabled and discoverable.
  If no route is marked, the first enabled, discoverable route is the default.
- `discoverable: false` keeps a route buildable and predictable but hides it from
  discovery.
- `patient_input_defaults: true` opts a patient-centric route into using its
  feature defaults for unrecorded patient values without persisting them.
- Each route has its own features, output descriptors, provider config, and
  rate-limit metadata. `slowapi` limits are static at decoration time; the
  current defaults are applied to the generic endpoints, while `rate_limits` is
  validated and exposed as discovery metadata.
- All prediction traffic goes through `/api/prediction-routes/{route_id}/predict`
  and `/api/prediction-routes/{route_id}/explain`. No route id is hard-coded in
  HTTP handlers.

### Route views and patient-facing SHAP guidance

Each route config may declare a non-empty, duplicate-free `views` list using
`medical` and/or `patient`. The first entry is the route page's default view
when the URL query parameter is absent, unknown, or not supported by the route.
Omitting `views` keeps the historical medical-only behavior (`["medical"]`):

```json
{
  "id": "commute-ndd-demo",
  "label": "NDD risk (demo)",
  "views": ["medical", "patient"],
  "provider": "commute_ndd"
}
```

Routes that select `patient` must declare a `shap` output and a patient-view
contract on their `RouteDescriptor` (returned in discovery as `patient_view`):

```json
{
  "patient_view": {
    "introduction": "Plain-language introduction for the selected patient.",
    "result_explanation": "Short plain-language explanation of the route result."
  }
}
```

Both texts must be non-empty strings. Startup fails with a clear configuration
error when a patient-view route has no `shap` output, no `patient_view`
contract, or an empty/malformed introduction or result explanation.

Patient guidance is optional and lives next to each entry in the route feature
list. Each direction is independent and optional:

```json
{
  "id": "family_history",
  "label": "Family history of dementia or other neurodegenerative disease",
  "dtype": "categorical",
  "patient_guidance": {
    "negative_contribution": "Associated with a lower estimated NDD risk.",
    "positive_contribution": "Associated with a higher estimated NDD risk."
  }
}
```

Discovery carries each feature's `patient_guidance` block. Missing, partial, or
empty guidance does not fail startup and still leaves the feature in discovery,
but the patient view excludes a feature from a card when that direction's text
is missing, before applying the top-three limit. A feature without
`negative_contribution` never appears under “Your Strengths”; it may still
appear under “Action Items” if it has a positive contribution and
`positive_contribution`. Likewise, a feature without `positive_contribution`
never appears under “Action Items”, and a feature with neither text appears in
neither card. No placeholder or description-less card is rendered.
The patient view finds the route's `shap` output by output type/id, derives
direction only from the sign of `shap_value` (negative → strengths using
`negative_contribution`; positive → action items using
`positive_contribution`; zero excluded), and does not require a particular
classification output id. “Your Strengths” uses green card styling and “Action
Items” uses red card styling, matching the legacy patient-view visual language.
The COMMUTE demo ships both views and uses each feature's `patient_guidance`
block; a feature may define either or both direction texts, and a missing
direction simply excludes that feature from the corresponding card.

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
  "route_id": "commute-ndd-demo",
  "features": { "age": 62, "sex_at_birth": 1 },
  "outputs": [
    {
      "type": "classification",
      "id": "risk",
      "label": "Estimated NDD risk",
      "value": {
        "label": "Lower risk",
        "score": 0.28,
        "risk_probability": 0.28,
        "direction": "lower",
        "threshold": 0.5
      },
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
presentation hints. The core validates ids and consistency and passes hints
through discovery unchanged; the frontend decides how to render them. There is
no global feature catalog or global model feature ordering in the core.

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
  `family_history`, `physical_activity`).
- `demographic` - stored in its own patient column (`date_of_birth`). The patient
  record also has a `had_covid` boolean and an optional `first_covid_date` for
  COVID-19 history; both are patient-record attributes and are not route inputs,
  so they are not part of the route-input feature catalog.
- `derived` - computed on demand and never stored (`age` from `date_of_birth`).
  Sending `age` in a patient update is rejected; it is not duplicated as a
  stored feature.

The catalog covers the clinical patient features and the canonical features used
by patient-centric COMMUTE routes, including demographics, comorbidities, and
lifestyle. It is aligned with the patient features needed by the PREDICTOM route,
so both the COMMUTE NDD demo and PREDICTOM routes resolve the same canonical
patient feature set. Treatment plans are not persisted and are not a patient
input source for route resolution.

### Patient updates

`PATCH /api/patients/{patient_id}` updates names, the required demographics, the
patient-level COVID-19 history fields, and canonical clinical features:

```json
{
  "last_name": "Byron",
  "date_of_birth": "1965-12-10",
  "had_covid": true,
  "first_covid_date": "2022-03-14",
  "clinical_features": {
    "family_history": 1
  }
}
```

`clinical_features` is a partial merge: provided values are validated and
merged into the stored canonical values. Unknown ids, wrong types, out-of-range
numbers, invalid categorical options, derived values, and demographic ids inside
`clinical_features` return HTTP 400. Patient create keeps its existing behavior
and status codes, including its clinical defaults.

`first_covid_date` is optional when `had_covid` is true and is validated as a
past-or-today date. A future date is rejected. When `had_covid` is false, the
date must be empty; a non-empty date is rejected, and setting `had_covid` false
clears any stored date. These are patient-record fields only and do not
parameterize the current prediction routes.

### Patient route inputs and mapping

A patient-centric route maps its model-facing feature ids to canonical patient
sources with an optional `patient_inputs` object in its route configuration.
The default is identity matching by feature id. An empty object opts in and uses
identity matching; explicit entries handle aliases, subsets, and derivations:

```json
{
  "id": "commute-ndd-demo",
  "label": "NDD risk (demo)",
  "provider": "commute_ndd",
  "patient_inputs": {},
  "patient_input_defaults": true
}
```

The built-in COMMUTE route uses this identity mapping: every route feature id
matches its canonical patient catalog id, and `age` is resolved through the
catalog's derived `date_of_birth` source. The route schema and its mapping contain
only canonical patient features.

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
built-in COMMUTE route opts in with identity clinical mappings and derived age
resolution.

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
    "family_history": 1,
    "age": 61
  },
  "missing": [
    {"feature_id": "vision_loss", "label": "History of vision loss", "required": false}
  ],
  "sources": {
    "sex_at_birth": {"kind": "patient_feature", "id": "sex_at_birth"},
    "family_history": {"kind": "patient_feature", "id": "family_history"},
    "age": {"kind": "derived", "from": "date_of_birth", "transform": "age"}
  }
}
```

`values` contains only the route's own feature ids, so a route that uses a
subset resolves only that subset. `missing` lists every unresolved feature with
its label and required flag. Required missing inputs are reported unless the
route opts into route-level `patient_input_defaults`; only an explicit
`default` source or that opt-in is used.

### Discovery contract

`GET /api/prediction-routes` returns every enabled, discoverable route:

```json
{
  "schema_version": "1",
  "default_route_id": "commute-ndd-demo",
  "routes": [
    {
      "id": "commute-ndd-demo",
      "label": "NDD risk (demo)",
      "description": "Synthetic in-process demonstration…",
      "provider": "commute_ndd",
      "order": 0,
      "default": true,
      "schema_version": "1",
      "features": [ … ],
      "outputs": [
        { "type": "classification", "id": "risk", "label": "Estimated NDD risk", "required": true },
        { "type": "shap", "id": "shap", "label": "NDD risk feature contributions", "required": true },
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

`default_route_id` is determined by the configured `default` flag (with
first-discoverable fallback), not by a hard-coded route id.

`POST /api/prediction-routes/{route_id}/predict` and `.../explain` accept either
`{"features": { ... }}` or a bare feature object and return the envelope above.

## COMMUTE NDD risk demo route

The built-in default route is `commute-ndd-demo` (`provider: commute_ndd`,
label `NDD risk (demo)`). It is a **demonstration placeholder**, not a validated
COMMUTE WP3 model. Future real prediction routes, including the COMMUTE WP3
models and the PREDICTOM route, register alongside or instead of it through the
same configuration mechanism.

### Synthetic data and model

- `app/defaults/commute_ndd_data.py` generates a deterministic synthetic
  cohort. A fixed `random_state` reproduces the same rows and target; the
  documented logistic target gives plausible directions without using real
  patient data. The target is a direct synthetic NDD risk outcome over the
  canonical patient feature set.
- `app/defaults/commute_ndd_model.py` fits a small
  `RandomForestClassifier`, exposes `feature_cols`, `predict_proba`,
  `get_shap_values`, `is_anomaly`, and `expected_value`, and caches the fitted
  model lazily behind a lock.
- An `IsolationForest` with a documented `contamination` is fitted on the
  held-out synthetic test split. `is_anomaly(profile)` returns `True` when the
  detector predicts `-1` (yes) and `False` otherwise (no).
- SHAP values explain the direct predicted NDD risk. Per-feature SHAP values sum
  to `risk_probability - expected_value` within the documented tolerance
  (`1e-4`), and the public feature contribution output lists every patient
  feature sorted by absolute contribution.
- The route config accepts `feature_set` (`commute_ndd`), `n_samples`,
  `n_estimators`, `random_state`, and `contamination`. Tests and deployments can
  inject smaller sizes without code changes.
- The route-scoped catalog lives in
  `app/defaults/commute_feature_definitions.json`. It uses the same canonical
  patient features needed by the PREDICTOM route and is independent of the
  legacy global feature catalog. It does not modify patient persistence or the
  canonical patient feature catalog.

### Risk semantics

For every patient the route evaluates the fitted model directly:

```text
risk_probability = model.predict_proba(profile)
```

The classification label threshold is:

- `risk_probability >= 0.5` → `Elevated risk`
- `risk_probability < 0.5` → `Lower risk`

This is a model-based estimate for demonstration. It is not a validated
clinical prediction and must not be used for diagnosis, prognosis, or treatment
decisions.

### Inputs

The route declares these 19 patient-facing features, validated against the
route-scoped catalog and the route feature list. Unknown or missing values
return HTTP 400 naming them. The feature set matches the canonical patient
features needed by the PREDICTOM route.

| Category | Features |
| --- | --- |
| demographics | `age` (18-100 in the route schema; patient-derived age validated 50-85), `sex_at_birth` (0 Female, 1 Male), `education` (1 "<= 6 years", 2 "7-12 years", 3 "> 12 years") |
| clinical | `family_history` (0 No, 1 Yes) |
| comorbidities | `hypertension`, `obesity`, `high_cholesterol`, `diabetes`, `head_injury`, `depression`, `hearing_impairment`, `hearing_aid`, `vision_loss` (0 No, 1 Yes) |
| lifestyle | `smoking`, `alcohol`, `living_alone`, `social_interaction`, `loneliness` (0 No, 1 Yes), `physical_activity` (0 "Not active at all", 1 "Not very active", 2 "Pretty active", 3 "Very active") |

`sex_at_birth` and `education` use the canonical patient catalog coding. The
route declares `patient_inputs` and resolves all inputs from the canonical
patient feature catalog through the patient-input bridge (identity matching,
with `age` derived from `date_of_birth`). `patient_input_defaults: true` fills
any unrecorded feature from this route catalog's default, so the profile
defaults produce a valid prediction without editing every field. The
patient-level `had_covid` and `first_covid_date` fields are shown in the profile
and list but are not route inputs and do not alter the prediction. It reads only
the selected patient record.

### Outputs

- `classification` (`id: risk`) contains `score` (the predicted risk
  probability), `label` (`Elevated risk` or `Lower risk`), `risk_probability`,
  `direction`, and `threshold`.
- `shap` (`id: shap`, label `NDD risk feature contributions`) contains all 19
  patient-facing features. Each entry has the patient's `selected_value`, its
  formatted label, the per-feature `shap_value`, `abs_shap_value`, and
  `direction`, sorted by absolute contribution to the estimated NDD risk.
  `direction=raises` means the feature increases predicted risk;
  `direction=lowers` means it decreases it. Metadata declares the
  `risk_prediction` basis and includes the model's expected baseline value;
  per-feature SHAP values reconcile the risk prediction relative to that
  expected value.
- `anomaly` (`id: anomaly`) is a boolean yes/no value with metadata naming the
  detector, contamination, and the explicit yes/no answer.
- `text_explanation` (`id: explanation`) is returned only by `/explain`. The
  NDD prompt is grounded in the predicted NDD risk and its feature
  contributions, omits treatment-resistance/depression framing, invents no
  PMIDs or clinical claims, and states that the output is model-derived, a
  demo, and not medical advice.
  `/predict` still works when the LLM is unavailable; `/explain` returns the
  existing clear 502 error. The existing explain daily cap still applies.

Example request:

```bash
curl -X POST http://localhost:8000/api/prediction-routes/commute-ndd-demo/predict \
  -H 'Content-Type: application/json' \
  -d '{"features": {"age": 62, "sex_at_birth": 1, "family_history": 0, "hypertension": 1, "obesity": 0, "high_cholesterol": 1,
  "diabetes": 1, "head_injury": 0, "depression": 0, "hearing_impairment": 0, "hearing_aid": 0, "smoking": 1, "alcohol": 1,
  "living_alone": 0, "social_interaction": 1, "physical_activity": 1, "loneliness": 0, "vision_loss": 0, "education": 2}}'
```

**Disclaimer:** the NDD risk demo uses synthetic data and an in-process
placeholder model for illustration only. It is not a medical device and must
not be used for diagnosis, prognosis, or treatment decisions.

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
