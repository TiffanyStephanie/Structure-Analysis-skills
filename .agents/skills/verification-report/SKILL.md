---
name: verification-report
description: Independently review bridge solver, design, optimization, modal results, and web exports. Use as a final gate or when results look suspicious; do not implement new features during the review.
---

# Independent verification and reporting

1. Work read-only first. Inspect configuration, tests, result files, and generated reports.
2. Recompute critical quantities with independent formulas or small scripts:
   - model counts and total member length;
   - total applied load and reactions;
   - selected section properties;
   - one controlling member stress and Euler load;
   - total structural mass;
   - one modal Rayleigh quotient.
3. Search specifically for:
   - Y/Z axis swaps;
   - rotations incorrectly fixed at pin supports;
   - roller UX incorrectly fixed;
   - double application of the 1.5 safety factor;
   - live-load mass included in modal analysis;
   - use of a truss-only result as the final design;
   - stale force results reused after section changes;
   - frequency reported in rad/s instead of Hz.
4. Compare all web-displayed values against result JSON.
5. List findings by severity: blocking, major, minor, documentation.
6. Do not approve the project if any blocking item remains.
7. Produce a final audit report with evidence, commands, tolerances, and unresolved limitations.
