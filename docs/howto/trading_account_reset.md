文件路径：docs/howto/trading_account_reset.md
文件名：trading_account_reset.md
文件职责：定义"纸面账户从头开始"的正式重置规范，指导后续新人或新 AI 在确认账本脏数据后，如何安全重置到总资产 200000、4 个 trader 当前持仓为 0，并清理受污染的计划/回放产物。

# 交易重置规范流程

- **结论小结**
  - 本规范要做的事，是把纸面账户切到一个全新的起点：总资产 `200000`、当前持仓 `0`、4 个 trader 都从空仓开始重新生成正式计划。
  - 为什么要这样做：如果历史账本已经被重复成交、来源混写或脏回放污染，继续沿用旧账户只会误判"策略是否真的能赚钱"。
  - 做完怎么判断有没有用：`account_snapshot_last.json` 显示现金约 `200000`、`positions={}`，`seat_ledger_last.json` 无旧持仓，下一次 `team current formal(trading_plan_final.json)` 正式计划在空仓背景下重新生成。

## 1. 适用场景

- 只在以下场景触发本流程：
  - 已确认正式 `account_epoch + account_events -> account_snapshot -> seat_ledger` 证据链存在脏数据；
  - 业务目标不是"保留旧纸面账户继续修补"，而是"从一个干净起点重新验证交易能力"；
  - 已确认旧正式交易计划、旧 replay 计划与旧回放 summary 的解释价值，低于"重新建立一套干净新证据链"的价值。
- 不适用场景：
  - 只是修一个单日计划；
  - 只是补一份回放；
  - 只是想继续保留历史纸面资金曲线做长期比较。

## 2. 核心原则

- **原则 1：先归档，再删除**
  - 不允许先直接硬删。
  - 人话：先把旧脏资产打包留底，后面万一要回看"当时为什么脏"，还有证据。
- **原则 2：重置主对象是 accounting，不是模型**
  - 本流程不改 RL、LGBM、Trader 风格、Reward、MarketEnv。
  - 人话：这是重置账户与证据链，不是重训模型。
- **原则 3：真正从头开始时，旧 `account_events.jsonl` 必须进入标准清理范围**
  - 不能只写一个新的 `account_epoch.json`。
  - 人话：旧成交事件还留着，未来同票再次出现时，旧席位归属和旧 lot 可能又被带回来。
- **原则 4：自动 reset 只归档正式主链资产，不顺手搬运 replay / research 大目录**
  - 当本次目标是"完全从头开始"时，自动 reset 默认只归档正式账户、正式计划和正式 latest 证据；`production_aligned_replay`、研究 channel、`*_generated_plans*` 这类大目录不再作为标准归档范围。
  - 人话：正式重置先把真钱模拟主链救回来，不再为了顺手保存研究目录，把 reset 拖成十几分钟。
- **原则 5：正式链和研究链必须分家**
  - 正式 `default/team` 回放只继承正式账户纪元与正式账本，不接受外部 `initial_account_snapshot`。
  - 研究 / 沙盒 / replay 可以显式传隔离账户快照，但产物必须落在独立目录，不能覆盖正式 `runtime_data/accounting/*`、`runtime_data/paper_trading_last.json` 或正式 `reports/trader_plans/*`。
  - 人话：正式钱包只认正式入口；研究钱包可以自己带种子，但必须在研究沙盒里自生自灭。

## 3. 当前代码事实（执行前必须知道）

- `account_epoch` 是正式的账户新纪元标记：
  - 契约：`docs/architecture/PROJECT_CONTRACTS.md`
  - 代码读取：`zservices/trading/trading_plan_offline_evaluation_service.py`
- `paper_trading_last` 会应用 `account_epoch.reset_at / initial_capital` 生成 T+1 执行/回放监控报告，但报告末态不是正式账户 SSOT：
  - 代码：`zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`
- 正式 `default/team` 回放当前会主动忽略外部 `initial_account_snapshot`：
  - 代码：`zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`
  - 业务语义：正式链只能继承正式纪元与正式账本，不能再被临时研究种子改写。
- `account_snapshot_last` 常态从 `account_epoch + account_events.jsonl` 重放正式现金/持仓；仅 reset 当日允许消费 `formal_account_epoch_initial_state` 空仓种子：
  - 代码：`zservices/accounting/account_snapshot_service.py`
- `seat_ledger_last` 是从 `account_snapshot_last` 派生：
  - 代码：`zservices/accounting/seat_ledger_service.py`
- 正式计划导出时会自动尝试刷新 `paper_trading_last`：
  - 代码：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`
- 当前正式重置入口已经固定：
  - UI 只能提交 `trading_account_reset` 后台请求；
  - 真正执行必须由 scheduler 正式链消费 `TRADING_ACCOUNT_RESET`；
  - 禁止 UI 进程直接删文件、播种账户，或给正式回放临时塞一个 `initial_account_snapshot`。
- 正式计划目录与 runtime 目录默认不进 Git：
  - `.gitignore` 已忽略 `reports/`、`runtime_data/`

## 3.1 新人最容易混淆的边界

- **正式账户重置**
  - 作用：把正式模拟盘切到新的账户纪元。
  - 正确入口：交易计划页里的"正式账户重置"按钮提交 request，由 scheduler 执行。
  - 正式效果：会归档旧正式账户证据，清理旧账本，播种新纪元空仓账户，再导出首批正式计划。
- **研究 / 沙盒回放种子**
  - 作用：给研究回放单独指定一个隔离账户起点，方便做对照。
  - 正确入口：研究脚本 / 研究目录 / 隔离 runtime channel。
  - 边界：只能影响研究产物，不能改正式账户摘要、正式账本和正式计划目录。
- **一句话区别**
  - 前者是在改正式钱包；
  - 后者是在研究沙盒里临时搭一个假钱包；
  - 两者不能混用。

## 4. 标准清理范围

- **4.1 必须清理：当前账户状态层**
  - `runtime_data/accounting/account_events.jsonl`
  - `runtime_data/accounting/account_snapshot_last.json`
  - `runtime_data/accounting/account_snapshot_history/`
  - `runtime_data/accounting/seat_ledger_last.json`
  - `runtime_data/accounting/seat_ledger_history/`
  - `runtime_data/paper_trading_last.json`
  - `runtime_data/paper_trading_history/`
- 为什么必须清理：
  - `account_epoch + account_events -> account_snapshot -> seat_ledger` 定义当前正式纸面钱包和持仓；paper 文件是与该纪元绑定的执行/回放监控产物，重置时需一并隔离，避免旧纪元报告被误读。
  - 不清理它们，就算写了新 `epoch`，也可能继续读到旧 lot、旧席位归属、旧纸面快照。

- **4.2 自动 reset 不再处理：research / replay 大目录**
  - `reports/trader_plans/`
  - 自动 reset 仍会处理正式 `reports/trader_plans/`，因为它属于正式计划主链。
  - 但以下目录/文件不再作为自动 reset 的标准动作：
    - `runtime_data/production_aligned_replay_history/`
    - `runtime_data/production_aligned_replay_last__<channel>.json`
    - `runtime_data/production_aligned_replay_history__<channel>/`
    - `runtime_data/production_aligned_replay_generated_plans/`
    - 其他实验型 replay 计划根（如以 `*_paired_replay_*`、`*_generated_plans*` 命名的目录）
  - 说明：
    - 这些目录通常体积大、文件多，是 reset 变慢的主要来源。
    - 如果后续确实要清理它们，建议单独走"研究资产整理/退役"动作，不要绑在正式账户重置里。

- **4.3 非账户核心证据：改走单独清理动作**
  - 以下文件/目录不再绑在正式 `TRADING_ACCOUNT_RESET` 里，而是改由单独清理动作处理：
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/trading_plan_offline_eval_history/`
  - `runtime_data/promotion_evidence_last.json`
  - `runtime_data/profit_path_diagnostics_last.json`
  - `runtime_data/profit_path_diagnostics_scene_last/`
  - `runtime_data/paper_trading_feedback_last.json`
  - `runtime_data/review/` 下依赖旧账户/旧计划的读板产物
  - `runtime_data/context_hub/`
- 当前代码里的单独清理入口：
  - `zservices.accounting.trading_account_reset_service.execute_non_account_artifact_cleanup(...)`
- 人话：
  - 这些不是"钱包本体"，而是从旧钱包和旧计划推出来的辅助证据。
  - 它们应该能单独下线，不该让正式账户 reset 顺手搬走。

- **4.4 不要动：模型与正式版本登记**
  - `runtime_data/trader_rl_incumbent_registry.json`
  - `runtime_data/stock_selector_registry__global.json`
  - `runtime_data/training_runs/`
  - `models/`
- 原因：
  - 本流程是重置纸面账户，不是重训系统，不应把模型主线一起抹掉。

## 5. 正式执行步骤

- 默认推荐入口：
  - 日常维护优先走 UI -> `trading_account_reset` request -> scheduler `TRADING_ACCOUNT_RESET`。
  - 下面步骤主要用于解释 scheduler 正式链背后到底做了什么，以及在极少数维护场景下如何人工核对。

- **步骤 1：停止相关长跑或周期写入**
  - 确保没有正在运行的 `trader_plan_export`、`paper_trading`、`production_aligned_replay`、`offline_eval` 任务。
  - 人话：先停笔，再换账本；否则一边删一边写，会把状态写乱。

- **步骤 2：归档旧纪元**
  - 建议在仓库外或专门归档目录保存一份：
    - `runtime_data/accounting/`
    - `runtime_data/paper_trading_last.json`
    - `runtime_data/paper_trading_history/`
    - `reports/trader_plans/`
  - 归档命名建议包含：
    - 操作日期
    - 原因（如 `dirty_accounting_reset`）
    - 操作者或 trace
  - 人话：让后续人一看就知道"这批旧证据为什么被下线"。
  - 说明：
    - 自动 reset 不再扫描和归档 replay / research 大目录；这些目录若要保留或清理，单独处理。

- **步骤 3：写入新的 `account_epoch.json`**
  - 最小推荐内容：
    - `schema_version: 1`
    - `epoch_id: trading_reset_<YYYYMMDD_HHMMSS>`
    - `reset_at: <新起点日期>`
    - `initial_capital: 200000.0`
  - 业务语义：
    - 从 `reset_at` 起，旧回放历史和旧出入金事件不再参与新纪元账户计算。

- **步骤 4：清空当前账户状态层**
  - 删除或清空：
    - `runtime_data/accounting/account_events.jsonl`
    - `runtime_data/accounting/account_snapshot_last.json`
    - `runtime_data/accounting/account_snapshot_history/`
    - `runtime_data/accounting/seat_ledger_last.json`
    - `runtime_data/accounting/seat_ledger_history/`
    - `runtime_data/paper_trading_last.json`
    - `runtime_data/paper_trading_history/`
  - 这一步是**标准动作**，不是可选项。

- **步骤 5：自动 reset 只清正式计划，不清 replay / research 大目录**
  - 自动 reset 会清理：
    - `reports/trader_plans/`
    - `runtime_data/accounting/`
    - `runtime_data/paper_trading_last.json`
    - `runtime_data/paper_trading_history/`
  - 自动 reset 不再清理：
    - `runtime_data/production_aligned_replay_history/`
    - `runtime_data/production_aligned_replay_last__<channel>.json`
    - `runtime_data/production_aligned_replay_history__<channel>/`
    - `runtime_data/production_aligned_replay_generated_plans/`
    - 其他实验型 replay 计划根
    - `runtime_data/review/`
    - `runtime_data/context_hub/`
    - `runtime_data/trading_plan_offline_eval_last.json`
    - `runtime_data/trading_plan_offline_eval_history/`
    - `runtime_data/promotion_evidence_last.json`
    - `runtime_data/profit_path_diagnostics_last.json`
    - `runtime_data/profit_path_diagnostics_scene_last/`
    - `runtime_data/paper_trading_feedback_last.json`
  - 原因：
    - 这些内容要么文件量大，要么只是派生证据，不属于"正式钱包重建"本身；绑在一起会拖慢 reset，也会放大误删面。

- **步骤 6：需要时再跑"非账户证据清理"**
  - 如果你确认旧纪元的 `review / context_hub / offline_eval` 证据也该下线，再单独执行一次非账户证据清理动作。
  - 当前服务入口：
    - `execute_non_account_artifact_cleanup(reason=..., request_id=...)`
  - 这样做的好处：
    - 正式 reset 先快速把新钱包立起来；
    - 证据清理是否要做、何时做，可以单独判断，不再和账户重置绑死。

- **步骤 7：播种新纪元首日账户**
  - 只在 reset 当日写一份带 `purpose=formal_account_epoch_initial_state` 的"空仓 + 200000 现金"种子 `paper_trading_last.json`；它是冷启动输入，不代表后续日期可持续沿用的正式账户。
  - 再派生：
    - `account_snapshot_last.json`
    - `seat_ledger_last.json`
  - 目的：
    - 让新纪元第一天就有一个可消费的 `account_config`
  - 人话：
    - 先把新钱包和空仓事实立住，再开始生第一天正式计划。

- **步骤 8：导出首批正式计划或明确等待真实快照**
  - 当 `reports/trader_plans/` 已被清空时，第一次正式 `trader_plan_export` 不应完全依赖默认主链自动推导账户。
  - 原因：
    - 默认导出链会尝试先基于 `reports/trader_plans` 刷 `paper_trading_last`；如果计划根目录还是空的，可能先卡在 `account_config_missing`
  - 正确做法：
    - 第一次导出时，必须显式传入"新纪元空仓账户"的 `account_config`
    - 但导出的 `as_of_date` 只能来自真实 `stock_selection_history` 快照；若最新快照日期早于 `account_epoch.reset_at`，不得用旧快照伪装 reset 当日计划
    - 此时 reset 任务应保持账户重置成功，并在 metadata 写 `waiting_for_stock_selection_snapshot`；等 reset 当日或之后的真实选股快照出现后，再由正式 `TRADER_PLAN_EXPORT` 生成新计划
    - 导出成功后，新的 `reports/trader_plans/<as_of_date>/trading_plan_*.json` 才重新成为正式基线
  - 人话：
    - 今天上午重置账户时，如果今天收盘后的选股快照还没出来，就只立新钱包，不造一个假"今天计划"。

- **步骤 9：重新启动正式链**
  - 首批正式计划写出后，再恢复周期性主链
  - scheduler 启动补洞应只补 `account_epoch.reset_at` 当日及之后的缺口；早于 reset_at 的旧纪元缺口应跳过，不应再尝试生成旧正式计划。
  - 再确认正式成交入账和派生快照刷新，并把 paper 报告仅作为执行监控核对：
    - `paper_trading_last.json`
    - `account_snapshot_last.json`
    - `seat_ledger_last.json`
  - 再补：
    - `offline_eval`
    - `promotion_evidence`
    - `profit_path_diagnostics`

## 6. 推荐验收口径

- **账户验收**
  - `runtime_data/accounting/account_snapshot_last.json`
    - `cash ≈ 200000`
    - `positions = {}`
    - `current_portfolio_value ≈ 200000`
- **席位验收**
  - `runtime_data/accounting/seat_ledger_last.json`
    - 4 个 trader 无旧持仓残留
    - 不应继续看到旧 symbol ownership
- **计划验收**
  - 新生成的正式 current 计划
    - 文件边界统一看 `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
    - 应基于空仓新账户生成
  - 如果 reset 当日真实选股快照尚未出现：
    - `trading_account_reset_initial_export.status = waiting_for_stock_selection_snapshot`
    - `reports/trader_plans/` 可以暂时为空；这不是 fallback，也不是失败，而是等待真实正式输入
- **证据链验收**
  - 新的 `paper_trading_last.json`、`offline_eval`、`promotion_evidence` 都应来自新纪元，不得继续引用旧 replay/旧正式计划目录

## 7. 风险提醒

- **风险 1：只写新 epoch，不清旧 `account_events`**
  - 后果：
    - 旧席位 lot 和旧成交归属可能继续影响新 snapshot
  - 正确做法：
    - 旧 `account_events.jsonl` 必须归档后清空

- **风险 2：把 replay / research 大目录绑进正式 reset**
  - 后果：
    - 正式 reset 会长时间停在"已清旧账本、未播种完新账本"的中间态
  - 正确做法：
    - 自动 reset 只处理正式主链；replay / research 大目录单独整理

- **风险 3：把模型也一起重置**
  - 后果：
    - 把"重置纸面账户"误做成"全系统回滚"，成本高且无必要
  - 正确做法：
    - 模型 registry / manifest / training_runs 不在本流程范围内

- **风险 4：scheduler 启动补洞误补旧纪元日期**
  - 后果：
    - 重置后 scheduler 可能尝试补 `reset_at` 之前的旧正式计划，虽然会因新账户快照缺失而失败，但日志会误导新人以为新纪元账户异常。
  - 正确做法：
    - 启动补洞只允许处理 `account_epoch.reset_at` 当日及之后的缺口；旧纪元缺口只记录跳过，不再重建。

## 8. 后续纪律

- 以后只要确认"纸面账户脏到不值得继续修补"，就按本规范执行，不要临时发明第二套 reset 流程。
- 正式回放一律不得再靠外部 `initial_account_snapshot` 改钱包起点；如果只是研究回放要换账户，请走研究沙盒，不要碰正式重置按钮。
- UI 触发重置必须同时满足：
  - 用户输入固定确认词 `确认重置`；
  - 用户输入的口令与环境变量 `TRADING_ACCOUNT_RESET_PASSWORD` 一致；
  - UI 只提交 request，不直接删除、归档、播种或导出计划；request 内只能写入 `auth_proof`，禁止写真实口令；
  - scheduler 消费 inbox 时必须复核 `auth_proof`，避免手工写 request 绕过 UI；
  - scheduler receipt / task metadata 返回成功后，UI 才能展示"重置完成"。
- 若 `TRADING_ACCOUNT_RESET_PASSWORD` 未配置，UI 应禁用提交按钮，并提示维护者在 `.env` 或容器环境变量里设置；不得在 UI 里临时设置或保存真实口令。
- 若未来要把本流程工具化，必须满足：
  - 先归档后删除；
  - 明确 trace/操作原因；
  - 不触碰模型主线；
  - Docker 内可正式执行与验证。
