# 路径: zservices/trading/trading_plan_generation_service_modules/DOMAIN_BOUNDARIES.md
# 文件: DOMAIN_BOUNDARIES.md
# 职责: trading_plan_generation_service 的内部模块“逻辑分包/领域边界”说明（不移动文件，稳定 import surface）。

## 目标

- 让 `zservices/trading/trading_plan_generation_service.py` 保持为唯一 production-facing 入口与 monkeypatch surface。
- 让 `*_modules/` 只承载实现细节（internal-only），并且按领域边界组织“可读性与可演化性”，避免主文件再次膨胀。
- 通过工程护栏（tests）阻止子模块互相依赖/静态绑定依赖，避免测试与生产语义脑裂。

## 领域分组（逻辑分包，不改变路径）

- 入口编排（Orchestration）
  - `trading_plan_generation_service_generate.py`

- 策略/限额（Policy & Limits，facts-only）
  - `trading_plan_generation_service_effective_limits.py`

- 市场环境（MarketEnv Evidence，facts-only）
  - `trading_plan_generation_service_market_env.py`

- 本地数据预检与剔除（Preflight & Auto-Exclusions，facts-only）
  - `trading_plan_generation_service_auto_exclusions.py`

- 波动率证据（Volatility Evidence，facts-only）
  - `trading_plan_generation_service_volatility_evidence.py`

- 治理（Governance，governed artifacts only）
  - `trading_plan_generation_service_inverse_vol_governance.py`

- 团队融合（Team Fusion）
  - `trading_plan_generation_service_team_signals.py`

- 团队诊断（Team Diagnostics，facts-only）
  - `trading_plan_generation_service_team_diagnostics.py`

- 可执行订单构建（Orders）
  - `trading_plan_generation_service_order_builder.py`

- 组合快照（Portfolio Snapshot）
  - `trading_plan_generation_service_portfolio_for_planner.py`

- 证据快照（Evidence Snapshot，facts-only）
  - `trading_plan_generation_service_trader_evidence_snapshot.py`

- 仲裁权重（Arbitration Weights，facts-only）
  - `trading_plan_generation_service_arbitration_weights.py`

- Trader signals（从 snapshot + 本地 OHLCV 派生）
  - `trading_plan_generation_service_trader_signals_snapshot.py`

## 依赖方向与禁止事项（强约束）

- 对外稳定入口（唯一）：`zservices/trading/trading_plan_generation_service.py`
- 子模块（internal-only）：
  - 禁止：子模块之间互相 import（包括相对导入与绝对导入 modules 包）
  - 禁止：子模块在模块顶层导入 canonical 并静态绑定依赖
  - 允许：在函数体内 runtime-bind `import zservices.trading.trading_plan_generation_service as svc`
  - 允许：`if TYPE_CHECKING:` 内导入类型（仅类型提示，不参与运行期依赖）

## 变更指南（新增/修改实现时）

- 新增“大段实现”：
  - 优先放入本目录并使用强呼应命名：`trading_plan_generation_service_<domain>_<topic>.py`
  - 主文件只保留 thin wrapper + 契约注释（不要把新逻辑直接堆回主文件）

- 需要跨领域复用时：
  - 优先复制“小而纯”的 helper 到调用侧（事实计算/格式化类），或提取到 canonical 里作为稳定 helper（仍由 canonical 暴露）
  - 不允许用“子模块互相 import”来偷懒（会引入循环依赖与 monkeypatch drift）

## 工程护栏（tests）

- 边界护栏测试：`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`
  - 会拦截：顶层导入 canonical、相对导入、子模块互相依赖、生产代码绕过 canonical 直接依赖 internal modules
