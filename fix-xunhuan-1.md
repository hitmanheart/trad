# 文件路径：fix-xunhuan-1.md
# 文件名：fix-xunhuan-1.md
# 文件职责：记录 trading_plan_generation_service_generate.py 延迟导入 / 循环依赖结构债的拆解方案。

# TradingPlan 循环依赖拆解方案（fix-xunhuan-1）

## 结论小结

- 结论：`trading_plan_generation_service_generate.py` 中的延迟导入问题真实存在，但当前不建议直接做大范围硬改。
- 直接原因：子模块运行期反向导入 `zservices.trading.trading_plan_generation_service as svc`，再从 canonical facade 取 helper、配置类和可 monkeypatch 的函数。
- 根因：`trading_plan_generation_service.py` 既是对外稳定入口，又仍承载大量 shared helper；子模块下沉后没有把 shared helper 迁到独立底层模块，导致子模块只能回头找主 facade。
- 当前影响：主要是工程结构债和 lint 债；不是当前订单、仓位、选股、RL 行为 bug。
- 推荐处理：单独做小步重构，不与业务修复、文档梳理或 metadata 修复混在一起。
- 2026-05-21 二次审核修正：第一轮不迁移 `TradingPlanGenerationConfig`，shared 模块也不放在 `trading_plan_generation_service_modules/` 内，避免破坏当前子模块边界。
- 2026-05-21 实施状态：已完成最小切片，并继续下沉纯 helper；已消除 `_build_plan_metadata()` 对主 facade 的运行期反向导入，其余业务编排 runtime import 暂不处理。

## 0. 本轮已实施范围

已完成：

1. 新增 `zservices/trading/trading_plan_generation_shared.py`。
2. 将 `_resolve_cost_model` 与 `_build_cost_model_snapshot` 从主 facade 下沉到 shared 模块。
3. 主 facade 继续导入并暴露 `_resolve_cost_model / _build_cost_model_snapshot`，保持外部调用兼容。
4. `generate.py::_build_plan_metadata()` 改为直接使用 shared `_build_cost_model_snapshot`，不再函数内 import 主 facade。
5. `transaction_cost_rate` 口径保持 `commission + slippage`，不改变交易计划业务语义。
6. 继续将 `_ensure_dir`、`_date_minus_days`、计划路径 helper、`_try_read_json_dict`、`_dedup_keep_order`、`_to_jsonable`、`_try_load_json` 下沉到 shared，主 facade 继续同名 re-export。
7. `generate_trading_plan_for_date()` 的 runtime helper 组已移除冗余 `_build_cost_model_snapshot` 绑定；已下沉的纯 helper 改为直接绑定 shared，业务编排 helper 仍通过主 facade runtime-bind，保留既有 monkeypatch / canonical import surface 行为。
8. 继续迁移 facts-only helper：`_build_signals_summary`、`_build_plan_summary`、`_extract_stock_selection_snapshot_path`、`_extract_excluded_symbols_from_plan_inputs_payload`，并让 `generate.py` runtime helper 组直接绑定 shared。
9. 继续迁移 facts-only diagnostics helper：`_attach_snapshot_universe_exclusions_to_plan_diagnostics`，facade 同名 re-export，`generate.py` runtime helper 组直接绑定 shared。

明确未做：

1. 未迁移 `TradingPlanGenerationConfig`。
2. 未拆 `generate_trading_plan_for_date()` 内的 runtime facade import。
3. 未迁移订单、仓位、RL、selector、TradingPolicy、ExitPolicy 相关依赖。
4. 未一次性消除全部 `PLC0415`。
5. 未修改正式交易计划路径命名、落盘结构或 latest/history/manifest 语义。

Docker/app 验证结果：

```bash
ruff check zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_shared.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_evidence.py
# All checks passed!

pytest -q tests/unit/zservices/test_trading_plan_generation_evidence.py::test_stable_plan_surfaces_seat_state_action_summary_when_budget_blocks_new_buy tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py::test_execute_trader_plan_export_prefers_explicit_snapshot_paths_over_completed_tasks
# 2 passed
```

继续下沉纯 helper 后补充验证：

```bash
ruff check zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_shared.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py tests/unit/zservices/test_trading_plan_order_builder.py
# All checks passed!

pytest -q tests/unit/zservices/test_trading_plan_order_builder.py
# 8 passed

python - <<'PY'
# 验证主 facade re-export 与 shared helper 的路径、日期、去重、jsonable 行为兼容
# shared helper compatibility passed
PY

python - <<'PY'
# 验证 generate.py 的 runtime helper 组已对下沉纯 helper 直接绑定 shared
# runtime helper shared binding passed
PY

python - <<'PY'
# 验证 signals/plan summary 与 snapshot path/exclusion 抽取 helper 已由 facade 和 generate.py 绑定 shared
# facts-only helper shared binding passed
PY

python - <<'PY'
# 验证 snapshot universe exclusions diagnostics helper 已由 facade 和 generate.py 绑定 shared
# snapshot universe exclusions helper shared binding passed
PY
```

扩大验证说明：`tests/unit/zservices/test_trading_plan_generation_missing_inputs.py` 当前有 2 个用例失败，失败点为测试环境缺少 RL serving 模型文件 `runtime_data/test/model_artifacts/models/trader_rl_explorer_2026-05-12_rl_explorer_20260513_133159_18281.zip`，不是本轮 helper 下沉、路径命名或 cost model 口径变化导致。

`PLC0415` 专项复核：`generate.py` 当前还剩 14 处延迟导入，符合本轮“只消除 `_build_plan_metadata()` facade 回流”的停止边界。

## 0.1 剩余 runtime helper 分类（2026-05-21 复核）

本轮复核目标：只判断 `generate.py::_resolve_generation_service_runtime_helpers()` 剩余 `svc.*` 是否可以继续拆，不直接迁移业务链路。

### 必须暂时保留 facade runtime-bind

这些项已有测试 monkeypatch、canonical patch surface 语义，或直接处在业务编排主链上。继续拆之前必须先补替代注入点或同步测试口径。

| helper | 保留原因 |
|---|---|
| `TradingPlanGenerationConfig` | 当前正式配置类仍在主 facade，对外 import surface 广；迁移会扩大配置契约影响面。 |
| `TeamDecisionCoordinator` | 测试直接 monkeypatch `TeamDecisionCoordinator` 或其 `build_team_signals`；直接绕开 facade 会破坏替身入口。 |
| `_get_unified_data_manager` | 多个订单、仓位、账户 schema 测试 monkeypatch 该入口；它也是本地数据管理器 canonical 入口。 |
| `_try_load_local_ohlcv` | 多个 trader signal / RL serving / reduce routing 测试 monkeypatch；涉及本地行情、sector/cyq feature、缓存。 |
| `_build_trader_signals_from_stock_selection_snapshot` | 多个 team gate、evidence、staleness 测试 monkeypatch；是 selector -> trader signals 关键行为边界。 |
| `_build_executable_orders_from_signals` | seat budget / offline compare 测试 monkeypatch；涉及订单生成和一手规则。 |
| `_apply_position_sizing_to_signals` | position sizing compare 测试 monkeypatch；涉及 sizing 语义。 |
| `_try_get_market_env_evidence` | staleness / market env 测试 monkeypatch；涉及市场环境证据入口。 |
| `_extract_candidate_symbols_from_stock_selection_snapshot` | RL serving switch 测试 monkeypatch；影响候选池输入。 |

### 不建议当前拆的业务 / 治理 helper

这些项未必都有直接 monkeypatch，但属于交易计划生成行为、治理、风险、diagnostics 或外部服务调用；继续迁移需要单独测试覆盖，不应和循环依赖 lint 债混在一起。

| helper | 当前判断 |
|---|---|
| `_apply_inverse_vol_governance_to_signals` | inverse-vol governance 行为，主 facade 注释已声明保留 monkeypatch surface。 |
| `_compute_effective_generation_config_for_day` | 当日有效配置与 policy override 行为，主 facade 注释已声明保留 monkeypatch surface。 |
| `_compute_local_ohlcv_freshness` | 依赖本地 OHLCV 加载与 freshness 诊断，先不拆。 |
| `_compute_local_volatility_evidence` | 波动率证据，虽然已有子模块实现，但属于治理证据链。 |
| `_build_portfolio_snapshot` | 账户/持仓快照，涉及 orders 输入。 |
| `_build_trade_gate_fact` | trade gate facts，调用 `TradeGateService`。 |
| `_derive_market_env_trader_suggestions_from_evidence` | 市场环境到 trader 建议映射，属于策略证据。 |
| `_merge_cap_factor` / `_suggest_cap_factor_from_market_env_evidence` | market-env cap 口径，暂不拆。 |
| `_risk_thresholds_from_ssot` | 风险阈值诊断读取，暂不拆。 |
| `_try_load_paper_active_trading_policy_override` | paper active policy override，主 facade 注释已声明保留 monkeypatch surface。 |

### 可作为后续小切片候选

这些更接近 facts-only 数据整形或诊断拼装，当前没有发现交易计划生成测试直接 monkeypatch。若继续推进，建议每次只迁 1-3 个，并加最小兼容断言。

| helper | 推荐处理 |
|---|---|
| `_attach_contract_validation` | 可考虑迁到 shared 或 contract helper，但要确认 contract import 失败降级语义不变。 |
| `_attach_snapshot_universe_exclusions_to_plan_diagnostics` | 已迁移到 shared，facade 同名 re-export，`generate.py` 直接绑定 shared。 |
| `_build_signals_summary` / `_build_plan_summary` | 已迁移到 shared，facade 同名 re-export，`generate.py` 直接绑定 shared。 |
| `_extract_stock_selection_snapshot_path` | 已迁移到 shared，facade 同名 re-export，`generate.py` 直接绑定 shared。 |
| `_extract_excluded_symbols_from_plan_inputs_payload` | 已迁移到 shared，facade 同名 re-export，`generate.py` 直接绑定 shared。 |
| `_filter_stock_selection_snapshot_excluding_symbols` | in-memory snapshot 过滤，需额外验证 symbols/scores 对齐不变。 |

结论：剩余 `svc.*` 不能一刀切直连子模块。下一步如继续，只建议从“可作为后续小切片候选”里挑 facts-only helper 迁移；订单、仓位、RL、selector、position sizing、market env 和 TeamDecisionCoordinator 继续保留 facade 入口。

## 1. 当前问题是否存在

存在。

用 Docker/app 执行 `ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py --select PLC0415`，方案制定时可扫出 15 处函数内 import；本轮最小切片后剩余 14 处。

其中与循环依赖根因最相关的是：

| 位置 | 当前做法 | 问题性质 |
|---|---|---|
| `_build_plan_metadata()` | 原先函数内 `import zservices.trading.trading_plan_generation_service as svc`，调用 `svc._build_cost_model_snapshot(cfg)`；本轮已改为直接使用 shared helper | 已消除的 facade 回流点 |
| `trading_plan_generation_service_generate.py:1705` | `generate_trading_plan_for_date()` 内 `import ... as svc`，再通过 `_resolve_generation_service_runtime_helpers(svc)` 取一批 helper | 子模块主入口回头依赖主 facade |

其他延迟导入包括 config、preflight、TradingPolicy、ExitPolicy、team exposure、team seat budget、RiskManager 等，有些是可直接上移的普通 lint 债，有些是为了避免重依赖或保持 best-effort 降级，不应一次性机械上移。

## 2. 为什么不能直接硬改

当前子模块目录的 `__init__.py` 明确写了边界规则：

- 禁止子模块顶层导入 `zservices.trading.trading_plan_generation_service` 并静态绑定函数/对象。
- 允许函数体内 runtime-bind `import zservices.trading.trading_plan_generation_service as svc`，以保持 tests monkeypatch 作用于 canonical 模块。

所以直接把这些 import 挪到文件顶部，会同时违反现有边界规则，并可能破坏测试里对 canonical facade 的 monkeypatch。

更关键的是，`generate.py` 当前从 `svc` 取的是一整组运行期 helper，包括但不限于：

- `TradingPlanGenerationConfig`
- `TeamDecisionCoordinator`
- `_build_cost_model_snapshot`
- `_build_portfolio_snapshot`
- `_build_executable_orders_from_signals`
- `_build_trader_evidence_snapshot`
- `_build_trader_signals_from_stock_selection_snapshot`
- `_compute_auto_exclusions_for_snapshot`
- `_try_get_market_env_evidence`
- `_try_load_json`
- `_try_load_local_ohlcv`

这些 helper 分布在主 facade 和多个子模块中。若一次性改 import 方向，容易造成：

- monkeypatch 失效；
- 子模块之间新增静态互相 import；
- facade 与子模块职责边界更混乱；
- 交易计划生成链路回归风险扩大。

## 3. 推荐拆解方案

### 3.1 第一步：只处理真正的主 facade 回流

目标先收敛最核心循环：

- `_build_plan_metadata()` 不再直接 import `trading_plan_generation_service as svc`。
- `generate_trading_plan_for_date()` 不再通过 `_resolve_generation_service_runtime_helpers(svc)` 从主 facade 批量取 helper。

不建议第一步处理所有 15 个 PLC0415，因为其中有些是 best-effort 或重依赖隔离，直接上移收益低、风险高。

### 3.2 第二步：新建 shared dependency 模块

建议新增一个底层共享模块，例如：

`zservices/trading/trading_plan_generation_shared.py`

职责：

- 放置不依赖主 facade 的纯 helper；
- 放置子模块与主 facade 都要用的稳定 helper；
- 避免子模块互相静态 import；
- 让主 facade 继续 re-export，保持外部 import surface 不变。

不建议把 shared 模块放在 `trading_plan_generation_service_modules/` 目录内。原因是该目录的 `__init__.py` 已明确写了“子模块之间禁止互相 import”的边界；如果 `generate.py` 静态 import 同目录 shared，会和现有工程护栏冲突。

候选迁移内容：

| 候选对象 | 当前位置 | 推荐归属 | 备注 |
|---|---|---|---|
| `_build_cost_model_snapshot` | 主 facade | shared | 第一轮可迁，但要同时迁或内联 `_resolve_cost_model` 逻辑 |
| `_resolve_cost_model` | 主 facade | shared | 第一轮若迁 `_build_cost_model_snapshot`，必须一起处理 |
| `_try_load_json` | 主 facade | shared | 通用本地 JSON helper，可作为第二批迁 |
| `_ensure_dir / _plan_path_for / _baseline_plan_path_for / _governed_plan_path_for / _held_add_experiment_plan_path_for` | 主 facade | shared 或 path helper | 可作为第二批迁 |
| `_to_jsonable` | 主 facade | shared | 可作为第二批迁 |

第一轮不建议迁移：

- `TradingPlanGenerationConfig`
- `TeamDecisionCoordinator`
- `_build_trader_signals_from_stock_selection_snapshot`
- `_build_executable_orders_from_signals`
- `_apply_position_sizing_to_signals`

原因：这些更接近业务编排或跨模块行为，迁移会扩大影响面。`TradingPlanGenerationConfig.transaction_cost_rate()` 当前调用同文件全局 `_resolve_cost_model`，如果只迁 dataclass 而不一起处理 cost model 依赖，会引入新的隐藏断点。

### 3.3 第三步：保持 facade 兼容

主 facade `trading_plan_generation_service.py` 继续保留原有名字：

```python
from zservices.trading.trading_plan_generation_shared import (
    _build_cost_model_snapshot,
    _try_load_json,
)
```

这样外部仍然可以从 `trading_plan_generation_service.py` 取原符号，老测试和工具不需要同步大改。

### 3.4 第四步：缩小 `_resolve_generation_service_runtime_helpers`

把 `_resolve_generation_service_runtime_helpers(svc)` 拆成两层：

- shared helper：从 shared 模块直接 import；
- 仍需 monkeypatch 的行为函数：短期继续从 facade runtime-bind。

第一阶段目标不是完全消灭所有 runtime import，而是把“纯 helper 也回头找 facade”的问题先切掉。

### 3.5 第五步：测试护栏

至少补以下测试：

- 生成 TradingPlan 时 `plan_metadata.stock_selection.snapshot_path` 仍落盘。
- `scheduler_trader_plan_export` 显式传入 `stock_selection_snapshot_paths` 时仍优先使用显式路径。
- 关键 monkeypatch 测试仍生效，例如 `_try_get_market_env_evidence`、`_build_trader_signals_from_stock_selection_snapshot` 这类测试替身不失效。

## 4. 可执行最小切片

推荐第一个 PR / 任务只做：

1. 新增 `zservices/trading/trading_plan_generation_shared.py`。
2. 只迁 `_resolve_cost_model` 与 `_build_cost_model_snapshot`，并确保 `transaction_cost_rate` 口径仍等于 `commission + slippage`。
3. 主 facade 从 shared re-export `_resolve_cost_model / _build_cost_model_snapshot`，保留外部兼容。
4. `generate.py::_build_plan_metadata()` 改为直接 import shared `_build_cost_model_snapshot`，消除该处对 facade 的 runtime import。
5. 保留 `TradingPlanGenerationConfig` 和 `generate_trading_plan_for_date()` 内 runtime import，暂不碰业务编排依赖。

这个切片的价值：

- 能先消掉一个确定的 facade 回流点；
- 风险小；
- 不影响交易行为；
- 给后续继续拆 `_resolve_generation_service_runtime_helpers` 打基础。

不建议第一轮直接做：

- 一次性消灭 15 个 PLC0415；
- 迁移 `TradingPlanGenerationConfig`；
- 一次性迁移 `TeamDecisionCoordinator`；
- 一次性拆订单生成、仓位、TradingPolicy、ExitPolicy；
- 修改子模块目录既有边界规则。

## 5. 验证方式

Docker/app 建议最小验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_shared.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py"
docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/test_trading_plan_generation_evidence.py::test_stable_plan_surfaces_seat_state_action_summary_when_budget_blocks_new_buy tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py::test_execute_trader_plan_export_prefers_explicit_snapshot_paths_over_completed_tasks"
```

如果继续拆 `_resolve_generation_service_runtime_helpers`，还需要加跑：

```bash
docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py"
```

## 6. 停止条件

遇到以下情况应停止继续拆：

- 测试需要大面积改 monkeypatch 入口；
- 子模块开始互相静态 import；
- facade re-export 无法保持原调用兼容；
- 需要改变 TradingPlan 业务行为、订单、仓位、RL serving 或 selector 输入；
- 只是为了消灭 lint 提示而扩大重构范围。

## 7. 当前建议

当前建议：不要把循环依赖拆解和 `fix-data-1` 后续验证混在一起。

本轮已经按“最小切片”拆出 cost model shared helper，并只消除 `_build_plan_metadata()` 这一处 facade 回流。后续如继续推进，应单独评估 `generate_trading_plan_for_date()` 的批量 helper runtime-bind，不建议在没有更完整 monkeypatch 影响面证据前继续扩大重构。
