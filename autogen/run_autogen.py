# 文件路径: autogen/run_autogen.py
# 文件名: run_autogen.py
# 功能: autogen 入口的迁移期薄 façade：委托到 zservices.autogen.run_autogen

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def main() -> None:
    logger.warning(
        "autogen.run_autogen 已迁移为 zservices.autogen.run_autogen（canonical）；"
        "请尽快改用新入口。",
    )
    from zservices.autogen.run_autogen import main as canonical_main

    canonical_main()


if __name__ == "__main__":
    main()
