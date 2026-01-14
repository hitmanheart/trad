#!/usr/bin/env python3
# 文件路径: scripts/ai/run_autogen.py
# 文件名: run_autogen.py
# 功能: scripts/ai 的迁移期薄 façade：委托到 canonical（zservices.autogen.run_autogen）

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


def _canonical_main() -> None:
    from zservices.autogen.run_autogen import main as canonical_main

    canonical_main()


async def main() -> None:
    logger.warning(
        "scripts.ai.run_autogen 已迁移为 zservices.autogen.run_autogen（canonical）；"
        "请尽快改用新入口。",
    )
    _canonical_main()


if __name__ == "__main__":
    asyncio.run(main())
