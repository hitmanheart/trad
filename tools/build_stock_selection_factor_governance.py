"""
文件路径：tools/build_stock_selection_factor_governance.py
文件名：build_stock_selection_factor_governance.py
文件职责：
- 手工生成 ICIR 特征组治理只读资产；
- 只读聚合 `stock_selection_quality_history` 与特征注册表 SSOT；
- 输出 `runtime_data/stock_selection_factor_governance_last.json`（+ history）。
"""

from __future__ import annotations

import json
from pathlib import Path

import config.path_manager as _path_manager


def main() -> int:
    from zservices.training.stock_selection_factor_governance_service import (
        generate_stock_selection_factor_governance,
    )

    pm = _path_manager.get_path_manager()
    runtime_dir = Path(pm.get_runtime_dir())
    payload = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
