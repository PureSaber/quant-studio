# Quant Studio 维护指南

- 使用 Python ≥3.12，按 [README](README.md) 的锁定安装和合成运行开始。先确认使用的研究记录目录、端口和设置文件，给测试单独分配临时目录。
- 页面路由在 `src/quant_studio/server.py`，模板在 `src/quant_studio/templates/`。执行顺序见 `runner.py` 的 template_readiness、preflight、run 和结果收集。分别核对可见入口、输入要求、子进程退出码、最终报告。
- `setup.py` 管理网页设置，`runtime.py` 解析独立解释器。两份 JSON 的区别见 [研究项目说明](RESEARCH_WORKSPACE.md)。改动解释器键时，检查向导发现、保存、重启加载和实际消费方。
- `/durable-research` 使用独立任务库与 Worker，`/today` 使用运维及账户配置。调试时以隔离样例验证，保留现有项目与账户状态。
- 配置及入口回归可运行 `python -m pytest -q tests/test_setup.py tests/test_runtime_profiles.py tests/test_server.py`。模板变更另核对对应原生预检、报告和失败日志。网页可打开只证明路由可达。
