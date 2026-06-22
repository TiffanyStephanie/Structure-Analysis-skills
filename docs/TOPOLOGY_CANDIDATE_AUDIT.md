# T0 Topology Candidate Audit

This is an audit-only candidate register. No member has been deleted.

- Active M1 members: 94
- Mandatory members: 62
- Candidate members: 32
- Candidate groups pending manual approval: 12
- Geometric deduplication 62/68/93 is excluded from topology weight reduction.
- Red candidates preserve full X/Z mirrors.
- Blue X-to-single-diagonal candidates preserve Y-axis 180-degree rotation only.
- The 10% flexibility and 90% minimum-singular-value gates are course-level filters.

## Candidate groups

| group | members | symmetry | mass kg | status | mutually exclusive |
|---|---:|---|---:|---|---|
| RED_XZ_01 | [17, 24, 41, 48] | full_x_z_mirror | 160.711516 | pending manual approval | RED_XZ_04 |
| RED_XZ_02 | [18, 23, 42, 47] | full_x_z_mirror | 124.997846 | pending manual approval | RED_XZ_03 |
| RED_XZ_03 | [19, 22, 43, 46] | full_x_z_mirror | 124.997846 | pending manual approval | RED_XZ_02 |
| RED_XZ_04 | [20, 21, 44, 45] | full_x_z_mirror | 160.711516 | pending manual approval | RED_XZ_01 |
| BLUE_Y180_01A | [72, 75] | y_axis_180_rotation | 79.670807 | pending manual approval | BLUE_Y180_01B |
| BLUE_Y180_01B | [77, 80] | y_axis_180_rotation | 79.670807 | pending manual approval | BLUE_Y180_01A |
| BLUE_Y180_02A | [73, 74] | y_axis_180_rotation | 79.670807 | pending manual approval | BLUE_Y180_02B |
| BLUE_Y180_02B | [78, 79] | y_axis_180_rotation | 79.670807 | pending manual approval | BLUE_Y180_02A |
| BLUE_Y180_03A | [82, 85] | y_axis_180_rotation | 102.433894 | pending manual approval | BLUE_Y180_03B |
| BLUE_Y180_03B | [88, 97] | y_axis_180_rotation | 102.433894 | pending manual approval | BLUE_Y180_03A |
| BLUE_Y180_04A | [83, 84] | y_axis_180_rotation | 102.433894 | pending manual approval | BLUE_Y180_04B |
| BLUE_Y180_04B | [86, 87] | y_axis_180_rotation | 102.433894 | pending manual approval | BLUE_Y180_04A |

## Boundaries

No deleted-topology stiffness solve, retained-section redesign, modal analysis, or topology acceptance is performed in T0.
