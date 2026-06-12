# 仓库入口与根目录文件说明（SSOT）

- 目标：让协作者快速判断`哪些文件是运行入口/关键工具/可再生产物`，减少误删与脑裂实现。
- 约束：本文件只描述事实与约定，不改变业务语义。

## 运行入口（Entry Points）

- `app.py`
  - 职责：统一入口（CLI / Web）。
  - Web 模式会启动 Streamlit（见 `web_ui.py`）。

- `web_ui.py`
  - 职责：Streamlit Web UI 入口脚本（页面渲染 + 后台服务异步启动）。
  - 依赖：被 `docker-compose.yml` 的 `app` 服务以 `streamlit run web_ui.py` 方式启动。

- `bootstrap_app_services.py`
  - 职责：跨层组合根（Composition Root）辅助注册。
  - 说明：为避免违反分层依赖合约，该文件刻意放在根目录（不属于 zui/zservices/zcore/zinfra 任一层包）。

- `docker-compose.yml`
  - 职责：容器编排入口（api/app/scheduler/mongo/redis）。

## 开发便捷入口（Developer Convenience）

- `Makefile`
  - 职责：提供少量开发/验证快捷命令（例如 `make smoke` / `make safe`）。
  - 约束：不承载生产运行逻辑；生产入口以 `docker-compose` / `app.py` / `web_ui.py` 为准。

## 可再生产物（不应留在根目录）

- 覆盖率产物已统一到 `reports/coverage/`
  - 聚合结果：`reports/coverage/coverage.xml`
  - HTML 报告：`reports/coverage/htmlcov/`
  - 宿主机 / 非 Docker 默认原始库：`reports/coverage/.coverage`
  - Docker 内默认 `pytest` 并发隔离分片：`/tmp/trad_coverage/.coverage.pytest.*`

## 根目录清爽策略（约定）

- 允许存在的根目录 Python 文件：仅`入口/组合根/极少量运行时补丁`。
  - 入口：`app.py` / `web_ui.py`
  - 组合根：`bootstrap_app_services.py`
  - 运行时补丁（如存在）：`sitecustomize.py`（用于路径/测试环境兼容）
- 任何测试产物、诊断输出、评估报告、覆盖率文件：必须落在 `reports/` / `runtime_data/` / `logs/` / `temp/` 等目录下。
