# 仓库入口与根目录文件说明（SSOT）

- 目标：让协作者快速判断`哪些文件是运行入口/关键工具/可再生产物`，减少误删与脑裂实现。
- 约束：本文件只描述事实与约定，不改变业务语义。

## 运行入口（Entry Points）

- `app.py`
  - 职责：Web 启动包装入口；默认或显式 `--web` 都会启动 Streamlit（见 `web_ui.py`）。

- `web_ui.py`
  - 职责：Streamlit Web UI 入口脚本（页面渲染 + 后台服务异步启动）。
  - 依赖：被 `docker-compose.yml` 的 `app` 服务以 `streamlit run web_ui.py` 方式启动。

- `bootstrap_app_services.py`
  - 职责：跨层组合根（Composition Root）辅助注册。
  - 说明：为避免违反分层依赖合约，该文件刻意放在根目录（不属于 zui/zservices/zcore/zinfra 任一层包）。

- `docker-compose.yml`
  - 职责：容器编排入口（api/app/scheduler/mongo/redis）。

- `zservices/jobs/data_update_scheduler/__main__.py`
  - 职责：唯一正式 scheduler 常驻进程入口。
  - 运行口径：由 `docker-compose.yml` 的 `scheduler` 服务使用 `python -P -m zservices.jobs.data_update_scheduler` 启动；`scheduler.py::DataUpdateScheduler` 是实现类，不是第二个进程入口。
  - 源码边界：正式进程从镜像内 `/opt/trad_release` 加载代码，宿主工作区 `/app` 只承载数据与持久化产物。

## 产物用途与目录边界（当前事实）

本节是新人和 AI 处理生成物时的第一张地图。目录名只用于导航，正式加载必须继续通过 registry、manifest 或专用 resolver；不得按文件名、修改时间或“最新存在的文件”猜测正式身份。

| 用途 | 当前主要位置 | 允许的消费者 | 清理原则 |
| --- | --- | --- | --- |
| 正式当前 selector | `runtime_data/stock_selector_registry__global.json` 指向的 selector manifest 和模型目录 | 正式 selector / 交易计划 | 只允许原子发布或按 registry 指针回滚；不得手删 current 文件 |
| 正式当前 RL | `runtime_data/trader_rl_incumbent_registry.json`、`runtime_data/training_runs/<run_id>/manifest.json`、serving snapshot | RL serving、正式计划 | 以 registry 和 manifest 为准；不得按目录 mtime 选冠军 |
| 正式下游事实 | `runtime_data/accounting/`、正式计划与正式执行读板 | accounting、计划、执行安全链 | 账户 reset 只按 reset 契约处理；不得用 replay/paper 文件替代正式账本 |
| 候选 / 研究 / shadow | `runtime_data/` 下带 `candidate`、`research`、`shadow`、`offline_compare` 或隔离 channel 的目录与文件 | 明确的 research、shadow、compare、replay 工具 | 不得写正式 registry、serving、账户、订单或正式 latest |
| 回放证据 | `runtime_data/production_aligned_replay_*` | 显式 replay / fair25d resolver、只读归因 | 必须带 runtime channel、request fingerprint 和窗口身份；不能作为正式 current fallback |
| 历史证据 | `runtime_data/*_history`、`runtime_data/tmp/run_receipts/`、`docs/archive/` | 历史解释、审计或迁移复核 | 没有有效消费者、引用和当前复现价值时可以按保留期删除；历史不是默认正式入口 |
| 临时产物 | `runtime_data/tmp/`、Python `__pycache__/` | 生成过程本身 | 可重建、无业务 SSOT；应按 TTL 或明确白名单清理，不得被加载器消费 |

当前尚未完成统一的物理目录迁移，因此不要自行新建 `formal/`、`research/` 第二套源码或运行主链。后续若采用统一产物生命周期身份，应先复用现有 manifest / resolver，在加载边界一次判定，再逐域迁移目录；在此之前，以上表格是导航和清理依据，不是允许新增平行路径的理由。

以下对象属于当前正式身份的最小集合：selector registry、四席 RL incumbent registry、逐席 completed manifest、serving snapshot、正式账户 epoch/events/snapshot。其他生成物默认按候选、研究、回放、历史或临时处理，除非专用 resolver 明确证明其正式用途。

## 开发便捷入口（Developer Convenience）

- `Makefile`
  - 职责：提供少量开发/验证快捷命令（例如 `make smoke` / `make safe`）。
  - 约束：不承载生产运行逻辑；生产入口以 `docker-compose.yml`、`app.py` / `web_ui.py` 和 scheduler package `__main__` 为准。

## 文档入口补充

- 当前正式总契约：
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 当前主线实施入口：
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/TEAM_DECISION_FUSION_GUIDE.md`
- 当前模型/训练治理入口：
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`
  - `docs/architecture/TRAINING_CONTAINER_ROUTING.md`
- 当前专题治理补充入口：
  - `docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md`
  - `docs/architecture/LOGGING_GOVERNANCE.md`
  - `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
  - `docs/architecture/TRADE_GATE_GOVERNANCE.md`
  - `docs/howto/add_new_data_type_checklist.md`
  - `docs/quality/testing_workflow.md`
  - `docs/quality/quality_gates.md`
- 当前设计候选/补强设计（非默认正式入口，但需要时可读）：
  - `docs/architecture/PANDERA_ROLLOUT_DESIGN.md`
- 文档入口健康约束：以上“当前”入口必须存在，且不得指向 `docs/archive/`、`docs/research/` 或 `docs/tech_debt/`；历史材料只能由 Archive 读法进入。回归测试为 `tests/unit/test_documentation_governance.py`。

## Archive 读法补充

- `docs/archive/*.md`
  - 默认视为历史归档与迁移来路，不作为当前正式实施入口，除非 `README.md` 明确点名。
  - 无当前消费者、且内容已被正式 SSOT 吸收的归档应删除；不得仅因“可能追溯”长期保留。
- `docs/architecture/*ARCHIVE*.md`
  - 虽然路径仍在 `docs/architecture/`，但当前语义同样按“历史追溯入口”理解。
  - 这些文件目前主要服务：
    - 历史主线来路追溯
    - 退役原因查询
    - 旧阶段设计压缩说明
  - 不得把它们直接当成今天的默认实施文档；当前实施优先读 `README.md` 和 `PROJECT_CONTRACTS.md` 点名入口。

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
