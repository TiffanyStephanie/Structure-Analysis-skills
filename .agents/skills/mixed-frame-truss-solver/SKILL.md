---
name: mixed-frame-truss-solver
description: Implement and verify the mixed structural solver: red group1 members as 3D frame elements and blue group2 members as axial-only 3D truss elements, with shared translations and selective rotational DOFs.
---

# Mixed frame-truss solver

1. Read the element family from `data/model.json`; never infer it from color at runtime.
2. Build the DOF map:
   - UX, UY, UZ for every node;
   - RX, RY, RZ only for nodes incident to at least one FRAME3D member.
3. Implement FRAME3D with axial, two-plane bending, torsion, coordinate transformation, and consistent mass.
4. Implement TRUSS3D with axial stiffness and axial consistent/lumped mass; no rotational DOFs and no end moments.
5. At a red-blue shared node, assemble both element contributions into the same translational DOFs.
6. Do not create release springs merely to model the blue member pin; the truss formulation already supplies no moment.
7. Add a mixed benchmark:
   - a frame member plus a pin-connected diagonal truss;
   - verify displacement compatibility at their common node;
   - verify the truss local end moment is identically absent;
   - verify no orphan rotational DOF exists at a truss-only node.
8. Assemble symmetric global K and M.
9. Apply supports by free-DOF extraction, not penalty stiffness.
10. Check force/moment equilibrium, rank, near-zero eigenvalues, and energy invariance under rigid coordinate rotation.
11. Export separate FRAME3D and TRUSS3D member-force tables.
