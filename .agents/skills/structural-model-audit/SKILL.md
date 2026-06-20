---
name: structural-model-audit
description: Audit this bridge's node coordinates, 97-member topology, support DOFs, load nodes, axes, symmetry, and member grouping before any structural solve. Do not use for changing geometry.
---

# Structural model audit

1. Read `data/model.json`, `data/analysis_config.yaml`, and `docs/PROJECT_SPEC.md`.
2. Treat X as longitudinal, Y as vertical, Z as transverse.
3. Validate:
   - exactly 29 unique node IDs;
   - exactly 97 elements;
   - all endpoints exist;
   - no unordered duplicate pairs;
   - no zero-length members;
   - envelope equals 24 m × 4 m × 6 m;
   - support DOFs match the project specification;
   - load nodes are exactly 2–6 and 14–18.
4. Generate `results/model_audit.json` and a human-readable Markdown report.
5. Classify all members into structural design groups. Use coordinate deltas plus explicit exceptions for end and central diaphragms.
6. Enforce symmetry-linked design variables and prove that every element is assigned exactly once.
7. Plot four diagnostic views: isometric, XY, XZ, and YZ. Label node and element IDs.
8. Do not silently repair data. On any mismatch, stop and report the exact node/element IDs.
9. Done only when automated tests verify all invariants.
