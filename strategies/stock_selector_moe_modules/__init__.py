"""
文件路径：strategies/stock_selector_moe_modules/__init__.py
文件名：__init__.py
文件职责：
- stock_selector_moe.py 的拆分子模块集合（保持主文件为稳定入口，避免大面积引用改动）。
"""

# 边界规则（工程护栏，避免测试/语义回归）：
# - 禁止：子模块之间互相 import（避免静态绑定与循环依赖）。
# - 禁止：子模块在模块顶层导入 `strategies.stock_selector_moe` 并静态绑定函数/对象（会导致 tests monkeypatch 失效）。
# - 允许：在函数体内 runtime-bind `import strategies.stock_selector_moe as svc`，再通过 `svc.<name>` 获取依赖。
# - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不影响运行期绑定）。
#
# 导航：
# - 领域边界说明：`strategies/stock_selector_moe_modules/DOMAIN_BOUNDARIES.md`
