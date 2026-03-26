"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service_modules/__init__.py
文件名：__init__.py
文件职责：
- trading_plan_offline_evaluation_service.py 的拆分子模块集合（保持主文件为稳定入口，避免大面积引用改动）。
"""

# 边界规则（工程护栏，避免测试/语义回归）：
# - 禁止：子模块之间互相 import（避免静态绑定与循环依赖）。
# - 禁止：子模块在模块顶层导入 `zservices.trading.trading_plan_offline_evaluation_service`
#   并静态绑定函数/对象（会导致 tests monkeypatch 失效或隐性回归）。
# - 允许：在函数体内 runtime-bind `import zservices.trading.trading_plan_offline_evaluation_service as svc`
#   再通过 `svc.<name>` 获取依赖。
# - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不影响运行期绑定）。
#
# 导航：
# - 领域边界说明：`zservices/trading/trading_plan_offline_evaluation_service_modules/DOMAIN_BOUNDARIES.md`
