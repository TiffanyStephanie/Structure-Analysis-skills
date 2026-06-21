# 阶段1模型审计报告

- 状态：passed
- 节点：29
- 单元：97
- FRAME3D：58
- TRUSS3D：39
- 总杆长：505.3220003388 m
- 设计组：11

## 不变量

- node_count: PASS
- unique_node_ids: PASS
- element_count: PASS
- unique_element_ids: PASS
- valid_node_references: PASS
- no_duplicate_unordered_elements: PASS
- no_zero_length_elements: PASS
- element_family_counts: PASS
- element_family_source_groups: PASS
- coordinate_envelope: PASS
- coordinate_axes: PASS
- support_dofs: PASS
- load_nodes: PASS
- metadata_counts: PASS
- total_member_length: PASS
- x_symmetry: PASS
- z_symmetry: PASS
- design_group_counts: PASS
- design_group_coverage: PASS
- symmetry_linked_design_groups: PASS

## 构件分组

- blue_central_transverse: 4 根 — [89, 90, 91, 92]
- blue_central_vertical: 3 根 — [93, 94, 95]
- blue_lower_plan_bracing: 12 根 — [71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 96]
- blue_lower_transverse: 7 根 — [59, 60, 61, 62, 63, 64, 65]
- blue_upper_plan_bracing: 8 根 — [82, 83, 84, 85, 86, 87, 88, 97]
- blue_upper_transverse: 5 根 — [66, 67, 68, 69, 70]
- red_end_diaphragm: 8 根 — [49, 50, 51, 52, 53, 54, 55, 56]
- red_lower_chord: 12 根 — [1, 2, 3, 4, 5, 6, 25, 26, 27, 28, 29, 30]
- red_upper_chord: 8 根 — [7, 8, 9, 10, 31, 32, 33, 34]
- red_vertical: 10 根 — [11, 12, 13, 14, 15, 35, 36, 37, 38, 39]
- red_web_diagonal: 20 根 — [16, 17, 18, 19, 20, 21, 22, 23, 24, 40, 41, 42, 43, 44, 45, 46, 47, 48, 57, 58]

本报告仅审计模型与构件分组，不包含有限元求解。
