# 路径: zservices/trading/trading_plan_offline_evaluation_service_modules/DOMAIN_BOUNDARIES.md
# 文件: DOMAIN_BOUNDARIES.md
# 职责: trading_plan_offline_evaluation_service 的内部模块“逻辑分包/领域边界”说明（不移动文件，稳定 import surface）。

## 目标

- 保持 `zservices/trading/trading_plan_offline_evaluation_service.py` 为唯一对外稳定入口。
- 将报告生成/诊断/辅助调参等大段实现下沉到 `*_modules/`，避免主文件再次膨胀。
- 防止子模块互相依赖与静态绑定依赖（避免循环依赖与隐性回归）。

## 领域分组（逻辑分包，不改变路径）

- Report generators（报告/汇总生成）
  - `trading_plan_offline_evaluation_service_report_generators.py`

- Execution diagnostics（执行诊断/对照）
  - `trading_plan_offline_evaluation_service_execution_diagnostics.py`

- Policy tuning support（辅助调参/策略支持）
  - `trading_plan_offline_evaluation_service_policy_tuning_support.py`

## 依赖方向与禁止事项（强约束）

- 对外稳定入口（唯一）：`zservices/trading/trading_plan_offline_evaluation_service.py`
- internal-only 子模块：
  - 禁止：子模块之间互相 import（包括相对导入与绝对导入 modules 包）
  - 禁止：子模块在模块顶层导入 `zservices.trading.trading_plan_offline_evaluation_service` 并静态绑定依赖
  - 允许：在函数体内 runtime-bind `import zservices.trading.trading_plan_offline_evaluation_service as svc`
  - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不参与运行期依赖）

## 工程护栏（tests）

- 边界护栏测试：`tests/unit/test_internal_modules_boundary_guards.py`
