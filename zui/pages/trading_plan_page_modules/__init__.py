"""
文件路径：zui/pages/trading_plan_page_modules/__init__.py
文件名：__init__.py
文件职责：交易计划页面（TradingPlanPage）的拆分子模块集合；避免 trading_plan_page.py 过大。
"""

# 边界规则（工程护栏，避免测试/语义回归）：
# - 禁止：子模块之间互相 import（避免静态绑定与循环依赖）。
# - 禁止：子模块在模块顶层导入 `zui.pages.trading_plan_page` 并静态绑定函数/对象。
# - 允许：在函数体内 runtime-bind `import zui.pages.trading_plan_page as svc` 再通过 `svc.<name>` 获取依赖。
# - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不影响运行期绑定）。
#
# 导航：
# - 领域边界说明：`zui/pages/trading_plan_page_modules/DOMAIN_BOUNDARIES.md`
