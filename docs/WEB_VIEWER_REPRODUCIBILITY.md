# Web Viewer Reproducibility

## Environment

- Node.js 20 or newer.
- pnpm 11.7.0.

## Install and Build

```powershell
cd web-viewer
pnpm install --frozen-lockfile
pnpm run build
pnpm run preview
```

## Data Contract

The viewer consumes:

- `web-viewer/public/data/project_manifest.json`
- `web-viewer/public/data/nodes.json`
- `web-viewer/public/data/structures.json`
- `web-viewer/public/data/modal_shapes.json`
- `web-viewer/public/data/results_summary.json`

These files are frozen W0 outputs. Rebuilding the frontend must not regenerate or modify them.

## Verification

Run:

```powershell
python -m pytest -q
ruff check .
cd web-viewer
pnpm install --frozen-lockfile
pnpm run build
```

The generated release package records file hashes in `CHECKSUMS.sha256` and `delivery_manifest.json`.
