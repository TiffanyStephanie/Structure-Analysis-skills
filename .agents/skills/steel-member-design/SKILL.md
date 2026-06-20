---
name: steel-member-design
description: Size grouped Q235 CHS members for the bridge under factored static loads using axial force, biaxial bending, Euler stability, self-weight iteration, and the L/400 displacement limit.
---

# Steel member design

1. Read the converged frame analysis result, section catalogue, member groups, and configuration.
2. Use the required baseline load of 60 kN downward at each of the ten load nodes.
3. Do not divide fy by 1.5 in the baseline; the load is already factored.
4. Separate the two design domains.
5. For each red FRAME3D member compute axial force, biaxial bending, torsion/shear if reported, combined utilization, Euler stability, and mass.
6. For each blue TRUSS3D member compute axial stress, tension/compression utilization, Euler stability in compression, and mass. Never assign bending stress to a blue truss member.
7. Use `min(A fy, Ncr)` for the course-level compression resistance and label it as a simplification.
7. Iterate structural self-weight when producing the recommended design:
   - solve with current sections;
   - update member self-weight;
   - redesign;
   - stop when both section assignments and mass converge.
8. Check maximum vertical deflection against 0.06 m.
9. Preserve group symmetry.
10. Produce:
   - `results/task1_sections.csv`;
   - `results/task1_members.csv`;
   - `results/task1_summary.json`;
   - a concise design report identifying controlling members and assumptions.
11. Also run the 45 kN/node alternative as sensitivity only; never combine it with the baseline.
