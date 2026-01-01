# fix-backtest-engine-daily-1：回测引擎收敛（最终只保留逐日回测引擎）

## 结论小结（军师决策）
- 最终目标：只保留一套“可交易语义一致、可复现、强防 lookahead”的逐日回测引擎（现状最接近的是 `backtest/engine/real_daily_backtest.py:RealDailyBacktestEngine`）。
- 迁移策略：走最小入侵（方案 A）——先“定 canonical + 建兼容适配 + 逐步迁移引用 + 最后删除旧引擎”，避免一次性断链。
- 质量红线：生产/训练/评估链路禁止任何“模拟/兜底假数据”；缺数据必须空态/显式降级/或 fail-fast；但 `tests/` 允许使用合成数据做机制验证（不落盘、不进入训练/生产、不被 UI 展示）。
- 成本口径：佣金/滑点必须以配置（SSOT）为准并写入回放/标签的 manifest，禁止依赖旧引擎默认值漂移。
- 依赖顺序：fix-backtest-engine-daily-1（本文件） → fix-trader-1 → fix-stock-selection-ml-1（下游）。

## 背景与现状（为什么要收敛）
- 当前存在多套回测/回放语义，导致：成本口径漂移、lookahead 风险、调用面碎片化、文档/测试/脚本不一致。
- 关键事实（Anti-Split 证据，仅列与本议题强相关命中）：
  - 旧引擎（事件驱动）：`backtest/engine/backtest_engine.py:BacktestEngine`，被 `autogen/*`、`zservices/autogen/*`、`scripts/ai/*`、部分 contracts/tests 引用。
  - 逐日引擎（T+1 开盘成交）：`backtest/engine/real_daily_backtest.py:RealDailyBacktestEngine`，已被 `zservices/trading/trade_gate_offline_compare_service.py` 引用。
  - “统一引擎回测器”（含 mock/模拟数据）：`backtest/engine/unified_engine_backtest.py`，属于演示/自检脚本性质，需按“禁止假数据进入生产链路”的红线重新治理。
  - 存在明显断链/重复入口：`zservices/autogen/run_autogen.py` 试图从 `zservices.backtest.backtest_engine` 导入，但该模块在仓库中不存在（需要修复或废弃）。


## Anti-Split 调研（关键词 + 命中摘要）
- 检索关键词（≤10）：
  - `BacktestEngine`
  - `RealDailyBacktestEngine`
  - `run_event_driven_backtest`
  - `real_daily_backtest`
  - `unified_engine_backtest`
  - `EvaluatorType.BACKTEST_ENGINE`
  - `EvaluationMode.BACKTEST`
  - `commission_rate`
  - `slippage_rate`
  - `trade_gate_offline_compare`
- 关键命中摘要（≤10，证明未脑裂）：
  - `backtest/engine/backtest_engine.py`（旧 BacktestEngine 实现）
  - `backtest/engine/real_daily_backtest.py`（逐日引擎 RealDailyBacktestEngine）
  - `backtest/engine/unified_engine_backtest.py`（含 mock 的“统一引擎回测器”脚本）
  - `autogen/evaluator.py`（直接构造 BacktestEngine）
  - `autogen/evolution_zoned.py`（直接构造 BacktestEngine）
  - `autogen/run_autogen.py`（直接构造 BacktestEngine）
  - `zservices/autogen/run_autogen.py`（断链导入：`zservices.backtest.backtest_engine` 不存在）
  - `zservices/trading/trade_gate_offline_compare_service.py`（已使用 RealDailyBacktestEngine）
  - `share/contracts/evaluation_mode_interface_contract.py` + `tests/contracts/test_evaluation_mode_contracts.py`（把“BacktestEngine”写进兼容矩阵）
  - `tests/e2e/test_unified_evaluation_pipeline.py`（评估管线 E2E，含 mock 数据，仅测试用途）

## 目标 / 非目标
- 目标（本计划最终交付）：
  - 仅保留“逐日回测引擎”作为系统唯一 backtest 实现；所有业务引用收敛到同一入口。
  - 保证回测输出可复现：同一输入（数据/成本/策略）=> 同一输出（portfolio_history/trade_history/metrics inputs）。
  - 统一成本 SSOT：佣金/滑点/最小成交额等口径一致、可追溯、可审计。
  - 同步更新测试与脚本：迁移过程中保持最小验证闭环可跑。
- 非目标（本计划不做或延后）：
  - 不在本阶段引入复杂 readiness gate（只做必要的 preflight fail-fast，避免“空洞回测”）。
  - 不做大规模分层重构/模块改名；以“薄适配 + 逐步迁移”优先。

## Contract-First（收敛后的最小稳定契约）
- Canonical Engine（唯一 backtest 入口）
  - 建议 canonical 类名（目标态）：`DailyBacktestEngine`（实现可以继续复用/重命名 `RealDailyBacktestEngine`）。
  - 最小接口：
    - `run_backtest(request_or_config, *, strategy_instance=None, market_data=None) -> dict[str, Any]`
  - 最小输入要求：
    - `EvaluationConfig`: `symbol/start_date/end_date/initial_capital/commission/slippage`（commission/slippage 来自 SSOT config；允许调用方覆盖但必须落盘到 manifest）。
    - `strategy_instance`：必须提供 `generate_signals(...)` 或 `generate_trading_signals(...)`（缺失直接 fail-fast）。
  - 最小输出要求（供下游统一消费）：
    - `portfolio_history: list[dict]`（至少包含 date/portfolio_value/cash/positions）
    - `trade_history: list[dict]`（至少包含 symbol/side/price/qty/timestamp 等可复现字段）
    - `engine: str`（固定为 `real_daily_backtest` 或最终统一名称）
    - `config_snapshot: dict`（写入 commission/slippage/universe_size/date_range 等关键口径）

## 迁移方案（方案 A：最小入侵 → 最终只留逐日引擎）

### 阶段 P0（立刻做）：定 canonical + 固化成本 SSOT + 建立兼容层
- [x] P0-1：把“逐日引擎”确认为唯一 canonical backtest 实现（目标态只留它）。
- [x] P0-2：成本口径收敛为 SSOT：
  - [x] 明确默认佣金/滑点来源（配置文件/统一配置对象），并禁止旧引擎 `commission=0.001/slippage=0.001` 这种隐式默认在训练/标签链路中生效。
  - [x] 在回测结果中写入 `config_snapshot`（至少 commission/slippage/min_trade_value）。
- [x] P0-3：兼容适配（migration shim，薄层）：
  - [x] 为现有调用方提供“旧入口 → 新引擎”的薄适配（只做 re-export / delegation，不引入新业务规则，不吞异常）。
- [x] P0-4：测试同步（最小验证闭环）：
  - [x] 新增/更新逐日引擎的单元测试（可用合成数据验证 T+1 语义与成本读取；不落盘、不进入训练/生产）。
  - [x] 更新 contracts 测试/说明中涉及 `BacktestEngine` 的“名称/兼容矩阵”口径：BacktestEngine 仅为兼容入口，唯一真实实现为逐日回测（T+1开盘成交）。

### 阶段 P1（短期）：统一评估路由（UnifiedTrainingEvaluator / SSOT / RL 入口）
- [x] P1-1：统一评估路由：把 `EvaluatorType.BACKTEST` 的实际执行路由切到逐日引擎。
- [x] P1-2：对齐输出 schema：逐日引擎输出写入 `config_snapshot`，下游不再依赖旧事件序列。
- [x] P1-3：更新 E2E 测试：
  - [x] 让 `tests/e2e/test_unified_evaluation_pipeline.py` 的 backtest 分支走逐日引擎（仍可用合成数据，但必须明确仅用于测试）。

### 阶段 P2（中期）：迁移业务引用面（autogen / scripts / system tools）并识别废弃点
- [x] P2-1：迁移 autogen：
  - [x] `autogen/*` 与 `zservices/autogen/*` 的回测入口统一到 BacktestEngine shim（委托逐日引擎）。
  - [x] 修复断链入口：`zservices/autogen/run_autogen.py` 的回测导入面已恢复（shim）。
- [x] P2-2：迁移脚本与工具：
  - [x] `scripts/ai/run_ai_framework.py`：使用 BacktestEngine shim（委托逐日引擎），不再依赖旧实现。
  - [x] 移除 `zservices/backtest/backtest_training_control_center.py`：该文件包含交互/Mock/print/input，不符合生产服务层约束，已从仓库生产代码删除。
- [x] P2-3：文档同步：README 中对回测引擎/成本口径的描述已同步为“逐日引擎为唯一目标态”。

### 阶段 P3（最终）：删除旧引擎实现（只留逐日引擎）
- [x] P3-1：删除旧事件驱动实现：`backtest/engine/backtest_engine.py` 已收敛为兼容 shim（旧实现已移除）。
- [x] P3-3：更新 contracts：将“BacktestEngine（实现）”从长期契约中移除或改为“逻辑名（由逐日引擎实现）”。

## 废弃/清理候选清单（本轮已识别，后续按阶段收敛）
- 已核实（2026-01-01）：
  - zservices/autogen/run_autogen.py：当前导入 zservices.backtest.backtest_engine.BacktestEngine 正常存在（不再断链）。
  - backtest/engine/unified_engine_backtest.py：文件已不存在（无需再迁移/删除）。
  - zservices/backtest/backtest_training_control_center.py：文件已不存在（已从仓库生产代码移除）。
  - backtest/engine/backtest_engine.py：已收敛为兼容 shim，旧事件驱动实现已移除。
- 已完成（2026-01-01）：
  - 为逐日引擎补齐单测：tests/backtest/test_real_daily_backtest_engine.py 覆盖 T+1 成交、成本影响、无数据 fail-fast。
  - 归档隔离实验回测脚本：已将 backtest/engine/monte_carlo_simulator.py 迁移到 tools/experimental/monte_carlo_simulator.py。
## 验证清单（每阶段最小可跑）
- 最小验证（P0 必跑）：
  - 语法检查（无产物）：按 Agents.md 约束执行。
  - `ruff check --select E,F,B,I,UP`
  - `mypy --strict .`
- 阶段验证（建议逐步补齐）：
  - 逐日引擎单测（新增）：验证 T+1 成交语义与成本注入。
  - E2E（评估管线）：验证 backtest 分支输出 schema 与 metrics 可用。

## 停止条件（防止扩大改动）
- 任何生产/训练/评估链路一旦发现“模拟/假数据兜底”进入结果/落盘/展示：立刻停止推进并改为 fail-fast/空态。
- 若迁移引发 import-linter 分层违规：停止扩大迁移面，先做薄 shim 或回退到“仅改路由、不改模块边界”。
