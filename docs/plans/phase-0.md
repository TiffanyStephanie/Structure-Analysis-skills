# 阶段0：项目骨架

## 目标

建立可安装、可启动和可测试的 Python 项目骨架，并验证权威输入可以被读取。

## 输入

- `data/model.json`：节点、单元、支座及加载节点。
- `data/analysis_config.yaml`：项目、单位及后续分析配置。
- 项目规范、决策记录和阶段0提示词。

## 输出

- `pyproject.toml`：构建、依赖、CLI、pytest 和 Ruff 配置。
- `src/bridge/`：配置读取、单位检查、日志配置和 CLI。
- `tests/`：配置、单位及 CLI 基础测试。
- 空的 `results/` 和 `web/` 目录占位文件。

## 不做事项

- 不实现 FRAME3D、TRUSS3D 或总体矩阵。
- 不进行静力求解、截面设计、结构优化或模态分析。
- 不开发网页展示功能。
- 不修改权威模型数据。

## 实现步骤

1. 配置 Python 3.11+ 的 `src` 布局和命令行入口。
2. 读取 UTF-8 JSON 与 YAML，并校验双方采用 m、N、kg、Pa。
3. 配置统一控制台日志。
4. 测试实际模型包含29个节点和97个单元。
5. 启动 CLI，运行 pytest 和格式检查，并复核模型文件哈希。

## 验证

- 模型计数：期望严格等于29和97；不设数值容差，失败表示读取路径或权威数据异常。
- 单位检查：两份输入必须严格等于 m、N、kg、Pa；失败表示单位体系不一致。
- CLI：返回码为0并报告项目、结构体系、计数和单位；失败表示入口或配置读取不可用。

本阶段不产生结构力学数值结果，因此不存在力学数值容差。

## 风险

- 单位或重力方向可能在后续阶段被误读。
- 支座约束必须以权威模型为准。
- 红蓝构件不得被后续实现统一为同一单元族。
- 纯蓝节点不得产生孤立转角自由度。
- 后续总体矩阵可能因自由度或边界错误产生奇异性。
- CLI 可运行不代表有限元或结构力学结果正确。

## 完成证据

- 安装：`uv pip install --python D:\Python\envs\mechanics\Scripts\python.exe --no-build-isolation -e .`；成功安装 `nianyuwan-bridge==0.1.0`。
- 测试：`python -m pytest -q`；收集7项，7项通过，用时0.07秒。
- 格式/静态检查：`ruff check .`；输出 `All checks passed!`。
- CLI：`nianyuwan-bridge` 和 `python -m bridge.cli`；均报告29个节点、97个单元及 SI 单位；默认输入锚定项目根目录，也支持用 `--model` 和 `--config` 显式覆盖。
- `data/model.json` SHA-256：`3EFCD21D7A5D7D81D88E397DB6740E2B47CDF42200A072382AA6A6116C439A96`。
- 本阶段没有生成结构响应、内力、截面、优化结果或模态结果。
