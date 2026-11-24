#!/usr/bin/env python3
"""旧交互式 pytest 入口，保留原路径供调用者迁移。"""

import sys

if __name__ == "__main__":
    sys.stderr.write(
        "此入口已停用。请在仓库根目录运行\n"
        "docker compose exec -T app python -m pytest <测试路径>\n"
    )
    raise SystemExit(2)
