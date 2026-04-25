# 路径: zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/DOMAIN_BOUNDARIES.md
# 文件: DOMAIN_BOUNDARIES.md
# 职责: scheduler_training_mixin 的内部模块“逻辑分包/领域边界”说明（不移动文件，稳定 import surface）。

## 目标

- 保持 `zservices/jobs/data_update_scheduler/scheduler_training_mixin.py` 为唯一对外稳定入口。
- 将训练/刷新/离线对照等大段实现下沉到 `scheduler_training_mixin_modules/`，避免主文件再次膨胀。
- 防止子模块互相依赖与静态绑定依赖（避免循环依赖与隐性回归）。

## 领域分组（逻辑分包，不改变路径）

- CandidateGeneration governance
  - `scheduler_training_mixin_candidate_generation_governance.py`

- MarketEnv training
  - `scheduler_training_mixin_market_env_training.py`

- Historical tombstone / data update
  - `scheduler_training_mixin_fundamental_analysis.py`
  - `scheduler_training_mixin_stock_pool_update.py`

- RL training（如启用）
  - `scheduler_training_mixin_rl_training.py`

- Trading plan offline eval / compare（facts-only / evidence-only）
  - `scheduler_training_mixin_trading_plan_offline_eval.py`
  - `scheduler_training_mixin_trade_gate_offline_compare.py`

- Cognitive layer（facts-only / read-only）
  - `scheduler_training_mixin_cognitive.py`

## 依赖方向与禁止事项（强约束）

- 对外稳定入口（唯一）：`zservices/jobs/data_update_scheduler/scheduler_training_mixin.py`
- internal-only 子模块：
  - 禁止：子模块之间互相 import（包括相对导入与绝对导入 modules 包）
  - 禁止：子模块在模块顶层导入 `zservices.jobs.data_update_scheduler.scheduler_training_mixin` 并静态绑定依赖
  - 允许：在函数体内 runtime-bind `import zservices.jobs.data_update_scheduler.scheduler_training_mixin as svc`
  - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不参与运行期依赖）

## 工程护栏（tests）

- 边界护栏测试：`tests/unit/test_internal_modules_boundary_guards.py`
