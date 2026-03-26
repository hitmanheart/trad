"""
文件路径：zservices/trading/trading_plan_generation_service_modules/__init__.py
文件名：__init__.py
文件职责：
- 交易计划生成（trading_plan_generation_service.py）的子模块目录；
- 仅用于承载主脚本拆分出的实现，避免主文件继续膨胀；
- 子模块只与主脚本交互，不作为对外稳定入口。

边界规则（工程护栏，避免测试/语义回归）：
- 禁止：子模块之间互相 import（避免静态绑定与循环依赖）。
- 禁止：子模块在模块顶层导入 `zservices.trading.trading_plan_generation_service`
  并静态绑定函数/对象（会导致 tests monkeypatch 失效）。
- 允许：在函数体内 runtime-bind `import zservices.trading.trading_plan_generation_service as svc`，
  再通过 `svc.<name>` 获取依赖（monkeypatch 仍作用于 canonical 模块）。
- 允许：`if TYPE_CHECKING:` 内从 canonical 导入类型提示（仅类型，不影响运行期绑定）。

导航：
- 领域边界说明：`zservices/trading/trading_plan_generation_service_modules/DOMAIN_BOUNDARIES.md`
"""
