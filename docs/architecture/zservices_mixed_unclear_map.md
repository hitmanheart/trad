# 文件路径：docs/architecture/zservices_mixed_unclear_map.md
# 文件名：zservices_mixed_unclear_map.md
# 文件职责：记录 `zservices/preflight` 与 `zservices/trading` 中 `mixed_unclear` 子集的二次分层地图，供后续低风险入口收口与白名单迁移使用。

## mixed_unclear 二次分层

## 当前处理状态

- 已完成低风险入口收口：
  - `scheduler_preflight_guard`：已下沉为 canonical 子域，顶层保留兼容入口；
  - `helper_only`：`team_gate_long_window_compare_summary_helpers.py` 已下沉到 `zservices/trading/team_gate_long_window_compare_summary/index_service.py`，旧文件在确认 runtime 零消费者后删除，并由 AST 测试禁止回流；
  - `candidate_generation_config_registry.py`：已下沉到 `zservices/trading/candidate_generation_config/index_service.py`，旧文件在迁完 scheduler 消费者后删除，并由 AST 测试禁止回流。
- 已完成低风险行为修正：
  - `candidate_generation_governance_service.py`：空 history 时返回显式 `HOLD / insufficient_samples`，不再把样本不足变成隐式异常。
- 当前停止条件：
  - `stock_selector_config_registry.py` 直接影响 selector registry、正式 replay、auto promotion 与 scheduler stock selection，不作为自动改动目标；
  - `stock_selection_service.py`、`candidate_generation_service.py`、`formal_evidence_summary_service.py`、`trading_plan_briefing_service.py` 均贴近正式主链或正式读板主装配器，不做无确认拆分；
  - `formal_evidence_summary_*` 其余短文件多为既有机械迁出安装模块，继续包一层 canonical 入口的收益低于跳转成本。

### formal_summary_aggregation

- `zservices/preflight/formal_evidence_summary_service.py`
- `zservices/preflight/formal_evidence_summary_payload.py`
- `zservices/preflight/formal_evidence_summary_layers.py`
- `zservices/preflight/formal_evidence_summary_profit.py`
- `zservices/preflight/formal_evidence_summary_team_gate.py`
- `zservices/preflight/formal_evidence_summary_step_c.py`
- `zservices/preflight/formal_evidence_summary_held_action.py`
- `zservices/preflight/formal_evidence_summary_rl_migration.py`
- `zservices/preflight/formal_evidence_summary_rl_mainline_io.py`
- `zservices/preflight/formal_evidence_summary_core_compacts.py`
- `zservices/preflight/formal_evidence_summary_utils.py`
- 归类原因：
  - 这组文件围绕 `formal_evidence_summary_service.py` 做聚合装配；
  - 同时承接 Team Gate、RL Step C、held_action、profit_path 等多类证据摘要；
  - 已靠近 promotion evidence 与正式复核读板，不适合作为低风险自动拆分首批。

### daily_brief_readout

- `zservices/preflight/trading_plan_briefing_service.py`
- `zservices/preflight/trading_plan_briefing_helpers.py`
- 归类原因：
  - 这组文件负责每日交易计划简报读板；
  - 直接读取 formal plan、governed plan、offline eval、promotion evidence 等最新产物；
  - 主装配器已贴近正式 latest/readout 边界，应优先只读盘点或只动 helper。

### candidate_generation_boundary

- `zservices/trading/candidate_generation_service.py`
- `zservices/trading/candidate_generation_governance_service.py`
- `zservices/trading/stock_selection_service.py`
- `zservices/trading/stock_selector_config_registry.py`
- 归类原因：
  - 这组文件位于候选生成、selector config、选股 wrapper 交界处；
  - 既有研究/治理 metadata，也直接影响正式选股输入边界；
  - 属于 mixed_unclear 重灾区，但主逻辑改动风险偏高，应先做边界清单，不急着改实现。

### scheduler_preflight_guard

- `zservices/preflight/data_update_scheduler_preflight.py`
- 归类原因：
  - 该文件只提供 scheduler 执行前的最小 fail-fast guard；
  - 消费者单一，当前仅被 `zservices/jobs/data_update_scheduler/runner.py` 使用；
  - 适合优先作为低风险 canonical 入口收口试点。

### helper_only

- `zservices/trading/team_gate_long_window_compare_summary/index_service.py`
- 归类原因：
  - 该 canonical 入口只做 compare summary helper / dataclass / diff build；
  - 不直接承担正式交易编排；
  - 旧顶层 shim 已删除，后续新增消费者应直接接 canonical 入口。

### high_risk_do_not_touch

- `zservices/preflight/formal_evidence_summary_service.py`
- `zservices/preflight/trading_plan_briefing_service.py`
- `zservices/trading/candidate_generation_service.py`
- `zservices/trading/stock_selection_service.py`
- `zservices/trading/stock_selector_config_registry.py`
- 原因：
  - 这些文件已经贴近正式证据聚合、正式读板、候选生成或选股主边界；
  - 若继续深入，容易触碰正式消费者、latest/history 语义或选股主链；
  - 当前专项默认只做低/中风险入口表达，不应在无额外确认下继续下钻。

## 当前推荐顺序

1. 先收 `scheduler_preflight_guard`：
   - 单消费者；
   - fail-fast guard 语义稳定；
   - 可用 canonical 子目录 + 顶层 shim 模式表达边界。
2. `helper_only` 已完成：
   - `team_gate_long_window_compare_summary_helpers.py` 已删除，canonical 入口为 `team_gate_long_window_compare_summary/index_service.py`。
3. `daily_brief_readout` 只优先看 helper，不碰主装配器。
4. `formal_summary_aggregation` 与 `candidate_generation_boundary` 先维持只读盘点，默认不自动深入。
