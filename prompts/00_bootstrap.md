# 阶段0：项目骨架

请先读取 `AGENTS.md`、`PLANS.md`、`docs/PROJECT_SPEC.md`、`docs/DECISIONS.md`、`data/model.json` 和 `data/analysis_config.yaml`。

目标：只建立可运行、可测试的 Python 项目骨架和结果目录，不实现完整有限元计算。

要求：
1. 先输出你识别到的硬约束、五个最大力学风险和计划；
2. 建立 `src/bridge`、`tests`、`results`、`web`；
3. 配置依赖、测试、格式化和一个 CLI 入口；
4. 添加配置读取、单位检查和日志框架；
5. 添加测试，确认能读取 29 个节点和 97 个单元；
6. 不要改变 `data/model.json`；
7. 运行测试并给出实际命令与结果；
8. 完成后停止，不进入单元刚度实现。

完成标准：项目可安装、CLI 可启动、基础测试通过、无几何改动。
