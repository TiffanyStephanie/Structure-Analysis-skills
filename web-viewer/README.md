# Nianyuwan Bridge Web Viewer

This directory contains the final static web viewer for the Nianyuwan bridge course design.

## Requirements

- Node.js 20 or newer.
- pnpm 11.7.0.

## Install

```powershell
pnpm install --frozen-lockfile
```

## Development

```powershell
pnpm run dev
```

Open the printed local HTTP URL in a browser.

## Production Build

```powershell
pnpm run build
```

## Preview Production Build

```powershell
pnpm run preview
```

The viewer must be served through HTTP. Do not rely on double-clicking `index.html`.

## Deployment Path

Vite is configured with `base: "./"` so the built `dist/` directory can be served from a subdirectory or non-root path.

## Data

The app reads only static JSON files from `public/data/`. These files are frozen outputs from the course project and are not recomputed by the viewer.

## Pages

- Overview
- M1 Structure
- Final Structure
- Deleted Members
- Modal Analysis

## Limitations

Modal shapes are normalized. Display scale and animation speed are visualization aids only. The viewer does not alter structural topology, section assignments, mass values, frequencies, modal vectors, or mode classifications.
