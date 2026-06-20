---
name: lightweight-optimization
description: Optimize the mixed red-frame/blue-truss bridge by staged discrete section sizing and guarded topology changes while preserving structural safety, stability, symmetry, connectivity, stiffness rank, and dynamic integrity.
---

# Mixed-system lightweight optimization

## Stage A: section optimization
1. Start from the feasible full 97-member Task 1 design.
2. Use separate section groups/catalogues for red FRAME3D and blue TRUSS3D members.
3. Every candidate must rebuild K and M, update self-weight, solve static response, and repeat all member checks.
4. Optimize section indices first; do not delete members in this stage.

## Stage B: topology sensitivity
5. Define mandatory and candidate-removable member sets.
6. Default mandatory red members:
   - longitudinal chords;
   - direct support-to-structure load-path members;
   - members required for basic frame continuity;
   - any member whose removal creates a mechanism.
7. Candidate removals may include redundant crossed diagonals or secondary braces in either red or blue domains, but only after structural proof.
8. Test one symmetric removal pair at a time before multi-member combinations.
9. For every topology candidate:
   - verify support-to-load-node graph connectivity;
   - assemble the actual mixed K;
   - reject new zero/near-zero modes;
   - rerun strength, Euler stability, and L/400 deflection;
   - rerun at least the first five modes and reject abnormal low-frequency degradation;
   - re-optimize retained sections before comparing final mass.
10. Blue member removal must not destroy transverse, torsional, or spatial stability.
11. Red member removal must not break the intended rigid-frame load path.
12. Record the structural rationale for each accepted deletion/addition.
13. Report results in three baselines:
   - original full-model Task 1 mass;
   - section-only optimized mass;
   - section-plus-topology optimized mass.
14. Never claim a global optimum unless a complete and proven search was actually performed.
