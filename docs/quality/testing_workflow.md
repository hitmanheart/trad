# Testing Workflow

## 0. 结论小结

- 当前测试治理只保留几条长期有效规则：
  - 契约优先
  - Docker 口径优先
  - 聚焦验证优先
  - 不为过测试而扭曲真实业务语义
  - Docker pytest 从仓库根运行时，临时 app/audit 日志必须写入容器本地 `/tmp/trad_pytest_logs`，不得把高频测试日志写入 `/app/logs` 共享盘；生产日志路径保持 `logs/` 不变。

## 1. 使用顺序

1. 先确认改动影响的模块与契约  
2. 再选最小测试集合  
3. 正式验收优先使用 Docker 容器口径  
4. 输出结果时说明：
   - 跑了什么
   - 通过/失败
   - 未验证项

## 2. 当前长期规则

- 代码与契约冲突时，优先修契约理解，不优先修测试表象
- 不新增第二套测试语义
- 不把宿主机结果当正式验收
- 风险越高，测试范围越广
- `docker-compose.test.yml` 的 `app-test` 内存上限为 4 GiB，且不使用容器交换空间。本地完整测试与正式日更、研究长跑错峰。镜像构建由 Docker BuildKit 执行，另看宿主提交内存余量。

## 3. 交易风险覆盖矩阵

### 3.1 目的与边界

- 本矩阵是交易测试范围的唯一长期入口；它按风险语义选择测试层，不以 Hypothesis、`parametrize`、测试文件数或覆盖率百分比作为目标。
- 当前正式交易语义是生成 T+1 执行计划，不自动向真实市场下单。交易闭环测试只能使用确定性 paper venue 和临时目录；不得读取或写入正式订单、资金、`runtime_data/accounting`、`reports/trader_plans` 或任何 latest/history/manifest。
- `scheduler` 是正式 request 的唯一消费者。E2E 可使用真实 request/inbox 文件协议、真实本地账本/快照实现和确定性外部替身，但不得启动正式 scheduler 常驻任务。

| 风险语义 | 生产者 -> 消费者 | 当前验证证据 | 下一层最小缺口 |
| --- | --- | --- | --- |
| 订单接受、整手、涨跌停、停牌、现金与部分成交 | `PaperTradingVenue` -> 执行诊断/账本 | `tests/unit/zcore/execution/test_paper_trading_venue_rules.py` | 属性测试证明任意合法边界输入不超现金、持仓和整手约束；决策表补齐接受/拒绝边界。 |
| T+1 可卖数量与席位归属 | venue/reducer -> 计划与统一账户快照 | `test_paper_trading_venue_rules.py`、`tests/unit/zservices/accounting/test_account_snapshot_service.py` | 属性测试证明当日锁定量永不被出售；参数化覆盖单席、多席和席位归属边界。 |
| 成交事实、费用、资金和持仓守恒 | `AccountLedger` -> `AccountSnapshotService` -> plan account config | `tests/unit/zservices/accounting/test_account_snapshot_service.py`、`tests/unit/zservices/test_offline_eval_execution_diagnostics_orders.py` | 属性测试证明重放后现金、持仓、费用自洽，重复物理成交不重复入账；真实本地持久化集成覆盖。 |
| 请求去重、claim、回执和恢复 | `task_request_inbox` -> `scheduler` task -> 计划导出 | `tests/integration/test_trading_persistence_recovery.py` 和 `tests/unit/zservices/test_task_request_inbox.py` 使用真实临时收件目录和调度替身，覆盖请求去重、过期领取恢复和失败重试。 | 串接真实调度进程的重启恢复与计划导出。 |
| 选股快照到正式计划和离线评估 | scheduler selection/export -> plan artifacts -> offline evaluation | `tests/e2e/test_formal_trading_day_pipeline.py` | 连接确定性 paper execution、成交回执、账本与快照，形成单日闭环。 |
| 计划契约、执行诊断与账本快照 | plan artifact -> execution facts -> account snapshot | `tests/e2e/test_formal_trading_critical_path_smoke.py` 验证产物读口。`tests/e2e/test_formal_trading_execution_recovery_e2e.py` 覆盖成交、现金受限部分成交、全部拒单、并发和中断恢复。`tests/zservices/trading/test_trading_plan_generation_service_team_default.py` 用同一份生成的正式计划验证 T+1 逐席卖出，以及账本和快照的持仓归属。 | 将实际选股入口接入同一次测试。 |

### 3.2 分层测试选择

- 属性测试：只用于无外部 I/O 的确定性核心。生成器必须反映真实价格、数量、日期、费用和持仓约束；禁止任意 JSON、过度 `assume` 或绕过契约构造对象。
- 参数化：只用于明确的业务决策表。case 必须使用业务语义化 id，覆盖接受与拒绝边界；不以文件占比为指标。
- 集成测试：使用真实本地文件实现验证 request、回执、账本、快照和恢复；外部行情、券商和 venue 必须为确定性替身。
- E2E：只验证跨边界语义，维持少量稳定场景。最小场景为正常日、拒单或部分成交、T+1/资金或风险约束、重复投递或重启恢复。

### 3.3 变更与验收纪律

- 修改订单、成交、资金、仓位、T+1、风险上限、账本、任务收件或恢复逻辑时，必须从本矩阵选择对应测试层；核心语义变更至少补一条能失败的不变量或业务决策边界。
- 覆盖率只用于防退化，不能作为单一放行或阻断条件；具体 baseline 仍以 `docs/quality/quality_gates.md` 为准。
- 每批测试治理先跑相关 Docker/app 测试、ruff、mypy、Import Linter 和 `git diff --check`；全量 `pytest -q` 仍是正式默认验收，除非任务范围或运行风险另有明确约定。
- 新增测试、fixture 或护栏必须复用本矩阵的生产者/消费者；无风险语义、验收命令或删除条件的测试流程不得固化。
- 防回流守卫：`tests/unit/test_trading_test_governance_guard.py` 只保护本矩阵及属性测试、决策表、持久化恢复、单日 E2E 的入口存在；它不统计测试数量，也不替代对应模块的行为验证。

## 4. 历史来路

- 本文由历史阶段的测试治理文档压缩迁移而来。
- 历史测试修复流水与阶段性命令清单不再作为当前入口保留。
