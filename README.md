# Nianyuwan Bridge Course Project Web Viewer

This repository contains the frozen Nianyuwan bridge course-project results and a static Three.js web viewer for reviewing the structural model, topology comparison, and first five modal shapes.

The web viewer is a pure static frontend. It does not include a backend and it does not recompute static analysis, topology optimization, section sizing, or modal results.

## Software Stack

- Vite
- TypeScript
- Three.js
- pnpm

## Version Requirements

- Node.js: 20 or newer is recommended.
- pnpm: 11.7.0, locked by `web-viewer/package.json`.

## Commands

Run the viewer through an HTTP server. Do not open `index.html` directly from the filesystem.

```powershell
cd web-viewer
pnpm install --frozen-lockfile
pnpm run dev
```

Production build and local preview:

```powershell
cd web-viewer
pnpm install --frozen-lockfile
pnpm run build
pnpm run preview
```

Convenience scripts are also provided:

```powershell
scripts/start_web_viewer.ps1
scripts/build_web_viewer.ps1
```

```sh
./scripts/start_web_viewer.sh
./scripts/build_web_viewer.sh
```

## Viewer Features

- Overview page with project summary and frozen data status.
- M1 structure viewer for the 94-member baseline.
- Final structure viewer for the optimized 86-member topology.
- Deleted member comparison view for members 17, 19, 22, 24, 41, 43, 46, and 48.
- Modal Analysis page with static phase previews and interactive animation for the first five modes.
- Responsive layout with collapsible controls.

## Project Layout

- `web-viewer/`: Vite, TypeScript, and Three.js frontend.
- `web-viewer/public/data/`: frozen JSON data contract consumed by the viewer.
- `src/bridge/export_web_data.py`: read-only exporter used to create the frozen web data.
- `docs/WEB_VIEWER_*.md`: delivery, user, reproducibility, and limitation notes.
- `release/web-viewer-final/`: generated final static release package.

## Frozen Data Sources

The web viewer reads the frozen JSON files in `web-viewer/public/data/`:

- `project_manifest.json`
- `nodes.json`
- `structures.json`
- `modal_shapes.json`
- `results_summary.json`

The viewer does not modify these files. The formal source traces are recorded in `project_manifest.json` and the delivery manifest.

## Known Limitations

- Displayed modal amplitudes are visual scaling only and do not represent actual dynamic displacement.
- Animation speed is for visualization only and does not represent real time.
- Members are drawn as straight line segments.
- The displayed steel mass is idealized member theoretical steel mass and excludes bridge deck, gusset plates, welds, and accessories.
