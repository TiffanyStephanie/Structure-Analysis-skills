# Codex 总控提示词

你正在开发“简化鲇鱼湾油港全焊接钢栈桥”的结构设计、轻量化优化和模态分析程序。

先完整读取：
- `AGENTS.md`
- `PLANS.md`
- `docs/PROJECT_SPEC.md`
- `docs/DECISIONS.md`
- `data/model.json`
- `data/analysis_config.yaml`
- `.agents/skills/` 下所有技能说明

执行原则：
1. `data/model.json` 是几何和拓扑唯一真源，禁止自行重画或猜测。
2. 主模型是刚—铰混合体系：红色group1用3D梁/刚架，蓝色group2用3D桁架；不得统一单元类型。
3. 严格依次执行 `prompts/00_bootstrap.md` 到 `prompts/07_final_audit.md`。
4. 每阶段先计划、后实现、再测试、再自审。
5. 某阶段验收失败时不得进入下一阶段。
6. 所有计算使用SI单位，显示时可转为kN、mm、MPa、Hz。
7. 不得用“代码能运行”代替力学验证。
8. 不得修改题目数据来让结果通过。
9. 不得隐藏自行假定；所有假定写入配置和报告。
10. 完成每阶段后提交一份：改动文件、测试命令、关键结果、未解决风险。

现在只执行 `prompts/00_bootstrap.md`，不要提前完成后续阶段。
