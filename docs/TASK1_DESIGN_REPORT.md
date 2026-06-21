# 任务一：M1基准结构截面设计报告

## 1. 结论

任务一在固定M1结构体系上得到课程级可行截面方案。正式设计基准为10个加载节点各施加60 kN竖向向下荷载、计入最终截面结构自重、Q235钢、`fy=235 MPa`、有效长度系数`K=1.0`。题目安全系数1.5已体现在60 kN设计荷载中，没有再次将屈服强度除以1.5。

冻结的任务一基准质量为：

```text
M_Task1 = 3697.352201 kg
```

基准工况计算结果：

| 验收项 | 结果 | 限值 | 结论 |
|---|---:|---:|---|
| 最大强度利用率 | 0.893657，构件5 | 1.0 | 通过 |
| 最大稳定利用率 | 0.995873，构件9 | 1.0 | 通过 |
| 最大竖向位移 `max(abs(UY))` | 0.045558 m，节点27 | 0.060000 m | 通过 |
| Kff | 164×164，rank 164 | 满秩 | 通过 |
| 总力相对平衡误差 | 6.907×10⁻¹⁵ | 1×10⁻⁸ | 通过 |
| 总力矩相对平衡误差 | 1.355×10⁻¹⁵ | 1×10⁻⁸ | 通过 |

## 2. 固定结构体系

- 节点：29个。
- 原始有限元记录：97条。
- M1活跃物理构件：94根。
- FRAME3D：74根；TRUSS3D：20根。
- inactive：62、68、93。
- 62由89、91分段替代；68由90、92分段替代；93由94、95分段替代。
- 上述停用属于重复有限元表达去重，不属于结构减重，不得计入任务二减重成果。
- 18组X形斜撑交叉处不建立公共节点，仅在端部传力。
- 任务一没有改变节点、坐标、支座、加载节点、单元类型、连接关系或设计分组。

## 3. 荷载、自重与收敛

基准外荷载为节点2、3、4、5、6、14、15、16、17、18各`-60 kN UY`。每轮根据当轮截面重新计算结构自重，并从零建立荷载向量，未累计上一轮自重。

截面沿严格增加A、Imin、W、J和单位质量的确定性候选链单调升级，不允许降级。第8、9轮截面向量完全相同，第9轮质量相对变化为0，连续两轮满足强度、稳定、位移、满秩和平衡门禁后收敛。

## 4. 最终26组截面

| group_id | element_family | member_ids | section_id | group_mass_kg |
|---|---|---|---|---:|
| frame_central_vertical_subdivided | FRAME3D | 94,95 | CHS-60x4 | 22.096706 |
| frame_end_diaphragm_short | FRAME3D | 49,50,53,54 | CHS-60x4 | 79.670807 |
| frame_end_diaphragm_long | FRAME3D | 51,52,55,56 | CHS-60x4 | 118.994404 |
| frame_lower_chord_end | FRAME3D | 1,6,25,30 | CHS-60x5 | 108.510610 |
| frame_lower_chord_midspan | FRAME3D | 3,4,27,28 | CHS-108x4 | 164.146960 |
| frame_lower_chord_transition | FRAME3D | 2,5,26,29 | CHS-60x5 | 108.510610 |
| frame_lower_transverse_central_subdivided | FRAME3D | 89,91 | CHS-60x5 | 40.691479 |
| frame_lower_transverse_end | FRAME3D | 59,65 | CHS-60x4 | 66.290118 |
| frame_lower_transverse_inner | FRAME3D | 61,63 | CHS-89x4 | 100.618930 |
| frame_lower_transverse_transition | FRAME3D | 60,64 | CHS-89x4 | 100.618930 |
| frame_upper_chord_midspan | FRAME3D | 8,9,32,33 | CHS-108x5 | 203.210779 |
| frame_upper_chord_transition | FRAME3D | 7,10,31,34 | CHS-108x5 | 203.210779 |
| frame_upper_transverse_central_subdivided | FRAME3D | 90,92 | CHS-60x4 | 33.145059 |
| frame_upper_transverse_inner | FRAME3D | 67,69 | CHS-60x4 | 66.290118 |
| frame_upper_transverse_outer | FRAME3D | 66,70 | CHS-60x4 | 66.290118 |
| frame_vertical_end | FRAME3D | 11,15,35,39 | CHS-60x4 | 88.386824 |
| frame_vertical_midspan | FRAME3D | 13,37 | CHS-60x4 | 44.193412 |
| frame_vertical_transition | FRAME3D | 12,14,36,38 | CHS-60x4 | 88.386824 |
| frame_web_diagonal_end | FRAME3D | 16,40,57,58 | CHS-159x4 | 345.976180 |
| frame_web_diagonal_midspan | FRAME3D | 18,19,22,23,42,43,46,47 | CHS-60x5 | 306.914353 |
| frame_web_diagonal_transition | FRAME3D | 17,20,21,24,41,44,45,48 | CHS-89x4 | 379.457746 |
| truss_lower_plan_bracing_end | TRUSS3D | 71,76,81,96 | CHS-60x4 | 159.341614 |
| truss_lower_plan_bracing_midspan | TRUSS3D | 73,74,78,79 | CHS-60x4 | 159.341614 |
| truss_lower_plan_bracing_transition | TRUSS3D | 72,75,77,80 | CHS-60x4 | 159.341614 |
| truss_upper_plan_bracing_midspan | TRUSS3D | 83,84,86,87 | CHS-89x4 | 241.857806 |
| truss_upper_plan_bracing_transition | TRUSS3D | 82,85,88,97 | CHS-89x4 | 241.857806 |

以上质量之和为`3697.352201 kg`。62、68、93不在构件清单中，也不计入质量和自重。

## 5. 控制构件

### 5.1 强度控制

构件5属于`frame_lower_chord_transition`，截面为CHS-60x5，受拉。控制位置为`x/L=0.535817`，即局部剪力为零的内部弯矩极值位置。控制内力为：

```text
N  = 163296.929 N
My = 222.860 Nm
Mz = 7.646 Nm
```

轴力—双向弯曲课程级强度利用率为`0.893657`。

### 5.2 稳定控制

构件9属于`frame_upper_chord_midspan`，截面为CHS-108x5，受压。控制位置为`x/L=0.542532`，控制数据为：

```text
N   = -264330.706 N
Afy = 380211.251 N
Ncr = 273281.828 N
NR  = min(Afy,Ncr) = 273281.828 N
My  = 258.632 Nm
Mz  = 9.291 Nm
```

压弯课程级稳定利用率为`0.995873`。其前一级CHS-108x4重新分析后的预计稳定利用率为`1.175942`，不满足要求。

## 6. 固定截面敏感性分析

四个敏感性工况均使用相同截面向量和`3697.352201 kg`质量，没有重新选择截面。

| 工况 | 最大竖向位移 m | 最大强度利用率 | 最大稳定利用率 | 结论 |
|---|---:|---:|---:|---|
| 45 kN/节点，K=1.0 | 0.036406 | 0.706815 | 0.769466 | 通过 |
| 60 kN/节点，K=0.8 | 0.045558 | 0.893657 | 0.723847 | 通过 |
| 60 kN/节点，K=1.0 | 0.045558 | 0.893657 | 0.995873 | 正式基准，通过 |
| 60 kN/节点，K=1.2 | 0.045558 | 0.893657 | 1.421461，构件9 | 敏感性警告，不满足 |

任务一正式基准始终是60 kN/节点、K=1.0。K=1.2仅用于揭示有效长度假定的敏感性，不因此改变任务一基准截面或`M_Task1`。

## 7. 课程级方法与适用边界

本任务采用：

- 线弹性、小变形、一阶空间FRAME3D/TRUSS3D分析。
- FRAME3D全长内力恢复，包含一致分布自重固定端力、固定采样点和剪力零点。
- TRUSS3D仅计算轴向内力，不计算梁弯曲或扭转验算。
- Q235名义屈服强度235 MPa。
- 压杆课程级抗力：`NR=min(Afy,π²EImin/(KL)²)`。
- FRAME3D轴力和双向弯曲采用透明的线性相加利用率。
- 剪力和扭转为报告量，不作为任务一主控制约束。

这不是完整GB 50017规范验算，也不是实际港口工程施工图设计。未覆盖内容包括但不限于：

- 规范柱曲线、整体稳定系数和梁柱相关公式；
- 截面分类、径厚比、局部屈曲和畸变屈曲；
- 初始缺陷、残余应力、二阶效应和材料非线性；
- 节点、焊缝、螺栓、节点板和局部承压设计；
- 疲劳、腐蚀裕量、断裂、施工阶段和温度作用；
- 风、地震、波浪、船撞及真实港口荷载组合；
- CHS市场供应和标准型钢目录核实。

现有CHS表仅为计算候选表，不宣称为已经核实的市场标准型钢目录。

## 8. 可追溯性

```text
data/model.json SHA-256:
3efcd21d7a5d7d81d88e397db6740e2b47cdf42200a072382aa6a6116c439a96

M1 overlay SHA-256:
1f67aa12865c56ed2a3340bd19c0806856b54491091be20cdbe4834fed1d8305

design groups SHA-256:
6d66b4ef42e8cc3ce2e33229cef9119860e69488dc2131bfca93ef23f493a807

final section vector SHA-256:
3fae42e3f9901df80b7c811a7c2846c13b1a7f9a6676d1ff43d50cfd93674b97
```

正式数据来源为`results/task1/`下的分组、迭代历史、截面分配、逐构件验算、控制构件、原始设计JSON和敏感性结果文件。
