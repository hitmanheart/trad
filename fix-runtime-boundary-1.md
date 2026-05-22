# 文件路径：fix-runtime-boundary-1.md
# 文件名：fix-runtime-boundary-1.md
# 文件职责：记录 TradingPlan 生成链路 runtime dependency 边界稳定化方案，作为后续减少 facade runtime import 的前置设计。

# TradingPlan Runtime 边界稳定化方案（fix-runtime-boundary-1）

## 结论小结

- 结论：当前不建议继续靠“搬 helper”来消除 `generate_trading_plan_for_date()` 的 facade runtime import。
- 直接原因：剩余 `svc.*` 多数不是 pure helper，而是业务主链、数据入口、订单入口、模型/证据入口或测试 monkeypatch surface。
- 推荐方案：新增一个显式 runtime dependency 对象，把当前从 `svc` 动态取的一组业务依赖集中表达出来；先兼容旧 facade monkeypatch，再逐步迁移测试和调用链。
- 本方案第一阶段只设计边界，不直接改变订单、仓位、RL、selector、market env、position sizing 行为。

## 1. 当前问题

`trading_plan_generation_service_generate.py::generate_trading_plan_for_date()` 当前仍有：

```python
import zservices.trading.trading_plan_generation_service as svc
...
) = _resolve_generation_service_runtime_helpers(svc)
```

这不是马上会导致运行失败的 bug，但它说明 `generate.py` 仍需要回头找 canonical facade 取业务依赖。

继续硬拆的风险较高，因为剩余依赖包括：

- `TradingPlanGenerationConfig`
- `TeamDecisionCoordinator`
- `_get_unified_data_manager`
- `_try_load_local_ohlcv`
- `_build_trader_signals_from_stock_selection_snapshot`
- `_build_executable_orders_from_signals`
- `_apply_position_sizing_to_signals`
- `_try_get_market_env_evidence`
- `_extract_candidate_symbols_from_stock_selection_snapshot`

这些符号已有测试 monkeypatch 或处在交易计划主链上，不能像 pure helper 一样直接下沉。

## 2. 目标

本方案目标不是立刻删除所有 runtime import，而是把依赖边界变成显式对象。

目标结构：

```text
generate_trading_plan_for_date()
  -> runtime: TradingPlanGenerationRuntime
       -> coordinator_cls
       -> data_manager_factory
       -> build_trader_signals
       -> build_orders
       -> load_ohlcv
       -> market_env_provider
       -> position_sizing
       -> ...
```

这样后续测试可以替换 runtime，而不是 patch 主 facade 全局函数；生产代码也能继续从 facade 构造默认 runtime，保持兼容。

## 3. 推荐设计

### 3.1 新增 runtime dataclass

建议位置：

`zservices/trading/trading_plan_generation_runtime.py`

职责：

- 只定义 runtime dependency 容器；
- 不承载交易业务逻辑；
- 不直接读写正式数据；
- 不 import `trading_plan_generation_service_generate.py`，避免反向依赖。

建议结构：

```python
@dataclass(frozen=True)
class TradingPlanGenerationRuntime:
    config_cls: Any
    coordinator_cls: Any
    apply_inverse_vol_governance: Callable[..., Any]
    apply_position_sizing: Callable[..., Any]
    build_executable_orders: Callable[..., Any]
    build_executable_orders_summary: Callable[..., Any]
    build_portfolio_snapshot: Callable[..., Any]
    build_trade_gate_fact: Callable[..., Any]
    build_trader_evidence_snapshot: Callable[..., Any]
    build_trader_signals_from_stock_selection_snapshot: Callable[..., Any]
    compute_auto_exclusions_for_snapshot: Callable[..., Any]
    compute_effective_generation_config_for_day: Callable[..., Any]
    compute_local_ohlcv_freshness: Callable[..., Any]
    compute_local_volatility_evidence: Callable[..., Any]
    derive_market_env_trader_suggestions_from_evidence: Callable[..., Any]
    extract_candidate_symbols_from_stock_selection_snapshot: Callable[..., Any]
    get_unified_data_manager: Callable[..., Any]
    merge_cap_factor: Callable[..., Any]
    risk_thresholds_from_ssot: Callable[..., Any]
    suggest_cap_factor_from_market_env_evidence: Callable[..., Any]
    try_build_trading_plan_generation_config_from_ssot: Callable[..., Any]
    try_get_market_env_evidence: Callable[..., Any]
    try_load_local_ohlcv: Callable[..., Any]
    try_load_paper_active_trading_policy_override: Callable[..., Any]
```

字段先精确覆盖当前 `_resolve_generation_service_runtime_helpers()` 里的剩余 `svc.*`，不要把已迁移到 shared 的 pure helper 放回 runtime。

当前确认应留在 shared / generate 直接绑定、不要进入 runtime 的 pure helper 包括：

- `_attach_contract_validation`
- `_attach_snapshot_universe_exclusions_to_plan_diagnostics`
- `_baseline_plan_path_for`
- `_build_plan_summary`
- `_build_signals_summary`
- `_date_minus_days`
- `_dedup_keep_order`
- `_ensure_dir`
- `_extract_excluded_symbols_from_plan_inputs_payload`
- `_extract_stock_selection_snapshot_path`
- `_filter_stock_selection_snapshot_excluding_symbols`
- `_governed_plan_path_for`
- `_held_add_experiment_plan_path_for`
- `_plan_path_for`
- `_to_jsonable`
- `_try_load_json`

### 3.2 新增 facade runtime factory

建议仍由 canonical facade 提供默认构造：

```python
def build_default_trading_plan_generation_runtime() -> TradingPlanGenerationRuntime:
    return TradingPlanGenerationRuntime(
        config_cls=TradingPlanGenerationConfig,
        coordinator_cls=TeamDecisionCoordinator,
        apply_inverse_vol_governance=_apply_inverse_vol_governance_to_signals,
        apply_position_sizing=_apply_position_sizing_to_signals,
        build_executable_orders=_build_executable_orders_from_signals,
        build_executable_orders_summary=_build_executable_orders_summary,
        build_portfolio_snapshot=_build_portfolio_snapshot,
        build_trade_gate_fact=_build_trade_gate_fact,
        build_trader_evidence_snapshot=_build_trader_evidence_snapshot,
        build_trader_signals_from_stock_selection_snapshot=_build_trader_signals_from_stock_selection_snapshot,
        ...
    )
```

这样现有 monkeypatch 仍能生效：

```python
monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", fake)
runtime = m.build_default_trading_plan_generation_runtime()
```

注意：factory 必须在调用时读取 facade 当前属性，不要在模块 import 时提前静态绑定。

### 3.3 generate.py 改为接收 runtime

第一阶段可以只在实现模块增加内部参数：

```python
def generate_trading_plan_for_date(..., runtime: TradingPlanGenerationRuntime | None = None) -> None:
    if runtime is None:
        import zservices.trading.trading_plan_generation_service as svc
        runtime = svc.build_default_trading_plan_generation_runtime()
```

这样旧调用方不变；测试可以逐步传入 runtime。

### 3.4 逐步替换 tuple unpack

当前 `_resolve_generation_service_runtime_helpers(svc)` 是长 tuple，容易错位。

建议迁移顺序：

1. 新增 runtime dataclass 和 factory，但保留旧 tuple 逻辑。
2. `generate.py` 内部先用 runtime 属性替代 3-5 个低争议依赖。
3. 增加 runtime binding 断言，确认默认 runtime 仍指向 facade 当前属性。
4. 每批替换后跑关键 Docker 测试。
5. 当全部 `svc.*` 被 runtime 覆盖后，删除 `_resolve_generation_service_runtime_helpers()`。

## 4. 不建议现在做的事

不建议第一步直接：

- 迁移 `TradingPlanGenerationConfig`；
- 迁移 `TeamDecisionCoordinator`；
- 直连订单生成子模块；
- 直连 RL serving；
- 直连 market env；
- 修改正式 scheduler 调用口径；
- 大面积改测试 monkeypatch。

这些会把“依赖边界治理”变成“业务主链重构”，风险过高。

## 5. 最小可执行切片

推荐第一个代码切片只做：

1. 新增 `zservices/trading/trading_plan_generation_runtime.py`。
2. 定义 `TradingPlanGenerationRuntime` dataclass。
3. 在 `trading_plan_generation_service.py` 增加 `build_default_trading_plan_generation_runtime()`。
4. 给该 factory 加测试：monkeypatch facade 某个依赖后，factory 返回的 runtime 使用 patch 后函数。
5. 暂不修改 `generate_trading_plan_for_date()` 主流程。

这个切片的价值：

- 先建立替代 monkeypatch 的显式边界；
- 不影响正式生成行为；
- 后续每次迁移都能围绕 runtime 做小步替换。

## 6. 验证建议

Docker/app 最小验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/trading/trading_plan_generation_runtime.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_generation_runtime.py"
docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/test_trading_plan_generation_runtime.py"
```

如果开始让 `generate.py` 消费 runtime，再加跑：

```bash
docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/test_trading_plan_generation_exclusions_and_staleness.py tests/unit/zservices/test_trading_plan_generation_evidence.py::test_stable_plan_surfaces_seat_state_action_summary_when_budget_blocks_new_buy tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py::test_execute_trader_plan_export_prefers_explicit_snapshot_paths_over_completed_tasks tests/unit/zservices/test_trading_plan_order_builder.py"
```

## 7. 停止条件

遇到以下情况应停止：

- 需要大面积改现有 monkeypatch 测试；
- runtime 字段开始承载 pure helper，导致 shared 边界倒退；
- 为了消 lint 改变订单、仓位、RL、selector、market env 或 position sizing 行为；
- 需要修改 scheduler 正式调用入口；
- 不能证明默认 runtime 与当前 facade 行为等价。

## 8. 当前建议

建议下一步只做“最小可执行切片”：新增 runtime dataclass、facade factory 和 factory 测试。

不要直接改 `generate_trading_plan_for_date()` 主流程。先让 runtime 边界存在并可测试，再逐步替换 tuple unpack。

## 9. 实施记录

### 9.1 第一切片

已新增：

- `TradingPlanGenerationRuntime`
- `build_default_trading_plan_generation_runtime()`
- factory monkeypatch 兼容测试

未改变：

- `generate_trading_plan_for_date()` 对外参数
- scheduler 正式调用入口
- 订单、仓位、RL、selector、market env、position sizing 业务语义

### 9.2 第二切片

`_resolve_generation_service_runtime_helpers()` 已开始通过默认 runtime 读取第一批前置依赖：

- `build_portfolio_snapshot`
- `try_build_trading_plan_generation_config_from_ssot`
- `try_get_market_env_evidence`
- `suggest_cap_factor_from_market_env_evidence`
- `derive_market_env_trader_suggestions_from_evidence`

这一批仍然由 facade factory 调用时绑定当前 facade 属性，因此保持既有 monkeypatch 兼容；后续可按同样方式小批量替换剩余 `svc.*`。

### 9.3 第三切片

`_resolve_generation_service_runtime_helpers()` 继续通过默认 runtime 读取事实/读取/配置类依赖：

- `compute_auto_exclusions_for_snapshot`
- `compute_effective_generation_config_for_day`
- `compute_local_ohlcv_freshness`
- `compute_local_volatility_evidence`
- `get_unified_data_manager`
- `try_load_local_ohlcv`
- `try_load_paper_active_trading_policy_override`

仍未迁移订单构建、仓位调整、RL serving、trade gate、trader evidence 等更靠近正式交易动作或主链诊断的依赖。

### 9.4 第四切片

`_resolve_generation_service_runtime_helpers()` 继续通过默认 runtime 读取低风险 glue 依赖：

- `config_cls`
- `coordinator_cls`
- `extract_candidate_symbols_from_stock_selection_snapshot`
- `merge_cap_factor`
- `risk_thresholds_from_ssot`

仍未迁移订单构建、仓位调整、trade gate、trader evidence、trader signals 等更靠近正式交易动作或主链诊断的依赖。
