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

### 当前实现状态

- 这套简洁设计能覆盖业务需要，但前提是“用途身份在加载边界判定”必须由代码执行；只写目录表不能阻止旧代码写盘。
- 已确认的硬护栏：正式 replay 不把全局 `runtime_data/trading_plan_offline_eval_last.json` 当作 writer；每个 replay 的 offline-eval 需要落在本次有效计划根下，且研究通道必须有独立 `runtime_channel`。
- 仍存在的历史命名债务：`runtime_data/tmp/rl_manual_compat_training*` 是当前仍可显式调用的正式专项训练外壳，不是历史回退入口；`compat` 只是名称误导，不能按历史垃圾删除。其重命名需要先迁移 CLI、UI、任务状态、诊断和测试消费者。
- replay 隔离根内部仍可能出现 `runtime_data/trading_plan_offline_eval_last.json` 这一“适配层文件名”。它不是仓库根级 SSOT，但仍是后续清理对象；在迁移完成前，禁止把它提升为全局 latest/history、正式冠军或默认回退。
- 当前 production-aligned replay 的计划根有两种同源物理表现：CLI 的 base root `runtime_data/production_aligned_replay_generated_plans/`，以及按 `runtime_channel` 派生的 `runtime_data/production_aligned_replay_generated_plans__<runtime_channel>/<request_fingerprint>/`。后者是当前研究/fair25d 运行态，不是历史残留；用途仍须由 replay request、receipt 和 report resolver 判定。
- 因此当前状态是“核心写盘边界已加护栏，目录物理统一尚未完成”，不能宣称所有代码都已经只通过统一路径构造器输出。

| 用途 | 当前主要位置 | 允许的消费者 | 清理原则 |
| --- | --- | --- | --- |
| 正式当前 selector | `runtime_data/stock_selector_registry__global.json` 指向的 selector manifest 和模型目录 | 正式 selector / 交易计划 | 只允许原子发布或按 registry 指针回滚；不得手删 current 文件 |
| 正式当前 RL | `runtime_data/trader_rl_incumbent_registry.json`、`runtime_data/training_runs/<run_id>/manifest.json`、serving snapshot | RL serving、正式计划 | 以 registry 和 manifest 为准；不得按目录 mtime 选冠军 |
| 正式下游事实 | `runtime_data/accounting/`、正式计划与正式执行读板 | accounting、计划、执行安全链 | 账户 reset 只按 reset 契约处理；不得用 replay/paper 文件替代正式账本 |
| 候选 / 研究 / shadow | `runtime_data/` 下带 `candidate`、`research`、`shadow`、`offline_compare` 或隔离 channel 的目录与文件 | 明确的 research、shadow、compare、replay 工具 | 不得写正式 registry、serving、账户、订单或正式 latest |
| 回放证据 | `runtime_data/production_aligned_replay_*` | 显式 replay / fair25d resolver、只读归因 | 必须带 runtime channel、request fingerprint 和窗口身份；不能作为正式 current fallback |
| 历史证据 | `runtime_data/*_history`、`runtime_data/tmp/run_receipts/`、`docs/archive/` | 历史解释、审计或迁移复核 | 没有有效消费者、引用和当前复现价值时可以按保留期删除；历史不是默认正式入口 |
| 临时 / 混合运行态 | `runtime_data/tmp/`、Python `__pycache__/` | 运行进度、回执、probe 和可重建诊断；`tmp/structure_intent_fullscope/` 是受契约保护的正式 LGBM 上游供给例外 | `tmp/` 不是整体可清理区；按子路径契约和消费者闭包清理，不得把临时文件当正式身份 |

当前尚未完成统一的物理目录迁移，因此不要自行新建 `formal/`、`research/` 第二套源码或运行主链。后续若采用统一产物生命周期身份，应先复用现有 manifest / resolver，在加载边界一次判定，再逐域迁移目录；在此之前，以上表格是导航和清理依据，不是允许新增平行路径的理由。

以下对象属于当前正式身份的最小集合：正式选股快照、正式计划、scheduler request/task/receipt、单日执行回执、selector registry、四席 RL incumbent registry、逐席 completed manifest、serving snapshot、正式账户 epoch/events/snapshot，以及 current-incumbents fair25d resolver 指向的冻结证据闭包。其他生成物默认按候选、研究、回放、历史或临时处理，除非专用 resolver 明确证明其正式用途。

生命周期只沿一条线解释：`created -> provisional -> completed -> candidate/frozen_evidence -> registry/serving current -> superseded -> retired -> cleanup_candidate`。目录、`*_last`、mtime 和文件名只提供位置或时序线索；每次加载必须以 registry、manifest、request/receipt 或专用 resolver 在边界一次判定用途。

### 路径状态（禁止按名称猜新旧）

| 状态 | 当前代表路径 | 约束 |
| --- | --- | --- |
| 当前可写 | `runtime_data/training_runs/`、`runtime_data/stock_selection_history/`、`runtime_data/production_aligned_replay_generated_plans/`、`runtime_data/production_aligned_replay_generated_plans__<runtime_channel>/<request_fingerprint>/`、带独立 channel 的 `production_aligned_replay_*` | 这些是当前代码仍在使用的路径；即使名称较早，也不能在消费者迁移前擅自改名。写入后必须由 registry、manifest、request fingerprint 或 channel 证明用途 |
| 历史只读 | 已登记的历史快照、归档和研究摘要 | 只能用于历史解释、审计或可重建研究；不得因为被文档提及而恢复为 current |
| 禁止回流 | 旧全局 `runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/trading_plan_offline_eval_history/`、`runtime_data/tmp/delete_*`、`runtime_data/tmp/rl_high_budget_training/`、已清空的 `runtime_data/compat_*_history/` | 这些路径已退役或仅为删除审计；不得成为新的 writer、fallback、latest 或长期研究根。研究 / replay 隔离根内的同名文件必须通过自身 manifest / resolver 解释，不得冒充全局旧入口 |
| 当前专项训练运行态 | `runtime_data/tmp/rl_manual_compat_training*` | 仅由显式专项训练入口及其状态读板消费；不得作为 incumbent、latest 模型或晋级证据。名称重命名前必须完成消费者迁移 |

物理目录不是生命周期 SSOT。同一个当前路径内可以同时存在正式引用、冻结证据、可重建研究和临时垃圾；加载器必须在 registry / manifest / 专用 resolver 边界一次判定，不能把“目录存在”解释为“仍然有效”。反过来，目录名看起来较旧也不等于已退役；是否退役以上表和当前生产者/消费者闭包为准。

### 代码写盘护栏（当前必须执行）

- 这张目录表已核对 selector、RL、production-aligned replay 和正式账户的主要入口，但不代表 100 多个散布的 `runtime_data` 读写点已经完成统一迁移。现有当前路径（例如 `runtime_data/training_runs/`、`runtime_data/stock_selection_history/`、`runtime_data/production_aligned_replay_*`）在没有完成消费者迁移前继续使用，不能凭目录名称自行重命名。
- 新代码只能复用现有路径构造器、manifest、registry 或专用 resolver；不得新增 `runtime_data/tmp/delete_*`、`runtime_data/tmp/rl_high_budget_training/`、空的 `runtime_data/compat_*_history/` 或其他已退役临时根。兼容入口只能留在适配层，不能成为新的生产或研究写盘入口。
- `runtime_data/tmp/` 是现有运行态的混合区，不是整体临时垃圾桶：`structure_intent_fullscope/` 由项目契约指定为 LGBM 正式上游供给，其他子路径仍需按各自生产者/消费者契约判断。新功能不得把模型、正式计划、账户事实或新的长期研究数据直接写到未登记的 `tmp` 子路径。
- 现有代码仍有少量历史物理路径，短期不做大搬迁；其约束方式是“路径冻结 + 产物身份在 manifest / resolver 边界判定 + 退役路径测试护栏”。因此新人或新 AI 不应只看目录名，也不能按 `latest`、mtime 或文件名猜正式身份。
- 新增或修改 writer 前必须先回答：它属于哪个 `runtime_channel`、写入哪个有效 run root、由哪个 manifest/receipt 证明完成、谁是消费者；无法回答时只能输出 no-write 诊断，不能写入 `runtime_data/tmp/` 或旧全局 latest/history。
- 改动路径前必须同时更新本文件、对应生产者/消费者测试和 README 导航；删除目录前必须完成消费者扫描、活动任务核验和删除后扫描。这个顺序比单纯增加更多目录更重要。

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
