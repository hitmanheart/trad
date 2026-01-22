"""zservices package.

约束：
- 保持 `__init__.py` import-light，避免隐式导入导致循环依赖/分层污染；
- 生产代码应显式导入具体模块（例如 `import zservices.trading.trading_plan_generation_service`）。
"""

from __future__ import annotations
