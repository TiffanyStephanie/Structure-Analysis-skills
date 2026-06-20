---
name: modal-analysis
description: Compute and validate the first five modes of the optimized bridge using the frame consistent mass plus lumped pipeline dead-load mass, excluding live-load mass.
---

# Modal analysis

1. Load the optimized sections and assemble K and consistent structural M.
2. Convert 300 kN pipeline dead load to mass with configured g.
3. Lump one tenth of that mass to each load node's UX, UY, and UZ translational masses.
4. Do not add the 100 kN pedestrian live load to M.
5. Apply the same support constraints used in static analysis.
6. Solve the symmetric generalized eigenproblem on free DOFs.
7. Discard nonpositive numerical eigenvalues only after diagnosing whether they are rigid-body modes or numerical defects.
8. Sort positive modes and return the first five.
9. Mass-normalize each mode and verify:
   - `Phi.T M Phi ≈ I`;
   - `Phi.T K Phi ≈ diag(omega^2)`;
   - residual norms are within tolerance.
10. Compute frequencies as `f=omega/(2*pi)`.
11. Classify each mode by dominant translational direction and inspect symmetry/antisymmetry.
12. Export frequencies, nodal mode vectors, normalization data, residuals, and animation scale metadata.
