# 阶段1：模型审计与成员分组

显式调用 `$structural-model-audit`。

完成几何、拓扑、支座、荷载节点和对称性审计，并生成成员设计分组。

必须交付：
- `results/model_audit.json`；
- `results/member_groups.csv`；
- 四个诊断视图；
- 自动化测试；
- 97 个单元全覆盖且无重复分组的证明。

不得写有限元求解器，不得靠网页画面猜坐标。若任何不变量失败，停止并报告。
