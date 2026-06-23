# Web Viewer Delivery

## Scope

The delivered web viewer is a static Vite, TypeScript, and Three.js application for presenting the frozen Nianyuwan bridge course-project results.

## Release Content

The generated release directory is `release/web-viewer-final/` and contains:

- `dist/`
- `README.md`
- `VERSION.txt`
- `CHECKSUMS.sha256`
- `frozen_artifacts.json`
- `browser_validation.json`
- `delivery_manifest.json`

The optional ZIP package is `release/web-viewer-final.zip`.

## Data Integrity

The release includes the five frozen JSON files copied by Vite into `dist/data/`. Their hashes are recorded in `CHECKSUMS.sha256` and `delivery_manifest.json`.

## Build Command

```powershell
cd web-viewer
pnpm install --frozen-lockfile
pnpm run build
```

## Preview Command

```powershell
cd web-viewer
pnpm run preview
```

The viewer must be served over HTTP.
