# Backend model components

This directory is the build-time home of operator-supplied model components. It is
empty in the repository on purpose: **model artifacts are never committed to GitHub.**

Only this README is tracked. Every other file under `backend/models/` is ignored by
the root `.gitignore`, and the Docker build context copies whatever is present on
disk at build time.

## Layout

Put each model component in its own directory named after the model id:

```text
backend/models/
├── README.md                 # tracked placeholder (this file)
└── <model-id>/               # local only, never committed
    ├── model.pkl
    ├── explainer.pkl
    ├── anomaly-detector.joblib
    └── manifest.json
```

Use one directory per model component and keep the directory names stable: providers
reference artifacts by path, for example `/app/models/<model-id>/model.pkl`.
Subdirectories may contain pickled models, SHAP explainers, anomaly detectors,
manifests, ONNX files, or any other artifact a provider's component descriptor names.

## Where the files live in the container

The backend image is built from the `backend/` build context. Its `Dockerfile` runs
`COPY models ./models` into the image, so everything present locally in
`backend/models/` at build time is copied to **`/app/models`** in the image.
Application code resolves that directory through the `models_dir` setting:

- default locally (source checkout): `backend/models`
- default in the image: `/app/models`
- override: `BACKEND_MODELS_DIR`

No host volume is required in production; the model-bearing image is self-contained.
Docker Compose's development override (`compose.dev.yml`) bind-mounts `./backend:/app`,
so the host `backend/models/` directory is visible at `/app/models` while developing.
Deployments that want to swap models without rebuilding may add an explicit read-only
mount themselves, for example:

```yaml
volumes:
  - ./backend/models:/app/models:ro
```

## Building and sharing a model-bearing image

Model files must be present locally *before* the build; the build then bakes them in.

```bash
# 1. Place the artifacts (never commit them).
mkdir -p backend/models/my-model
cp /path/to/trusted/model.pkl backend/models/my-model/

# 2. Build the image from the backend build context.
docker build -t commute-dashboard-backend:my-model ./backend

# 3. Smoke check that the artifacts are inside the image.
docker run --rm commute-dashboard-backend:my-model \
  python -c "from pathlib import Path; print(sorted(p.name for p in Path('/app/models').iterdir()))"
```

Share the image without pushing artifacts to GitHub:

```bash
# Image archive for external collaborators
docker save commute-dashboard-backend:my-model -o commute-dashboard-backend-my-model.tar
# recipient
docker load -i commute-dashboard-backend-my-model.tar

# Or push to a container registry both parties can access
docker tag commute-dashboard-backend:my-model <registry>/commute-dashboard-backend:my-model
docker push <registry>/commute-dashboard-backend:my-model
```

Real artifacts can be large. Expect the image size to grow by the size of
`backend/models/` (models, explainers, and their dependency files), and note that
every image tag carries its own copy. Keep only the components a deployment needs.

The frontend image is unchanged and never contains model artifacts.

## CI and release images are artifact-free

CI builds and tests only the tracked checkout, which contains `backend/models/README.md`
and nothing else. CI never downloads, fetches, mounts, or requires model artifacts, and
release workflow images are therefore model-free by construction. A model-bearing image
is a local build artifact that is shared separately from source control.

## Ownership, licensing, and trust

- Artifacts are operator-supplied. Confirm the license and redistribution rights for
  every file before baking it into an image, and keep the corresponding attribution or
  license text next to the artifact.
- Do not bake secrets, credentials, patient data, or other personal data into the image.
- **Pickles and other executable serialization formats can run arbitrary code when
  loaded.** Treat every artifact as trusted input from an operator, keep artifacts out
  of untrusted distribution channels, and prefer non-executable formats where possible.
- Artifact paths are configuration, never request data. API requests must not be able to
  select arbitrary artifact paths; providers resolve paths from `settings.models_dir`
  and their own trusted descriptors.
