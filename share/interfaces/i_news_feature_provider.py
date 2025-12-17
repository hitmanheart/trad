#!/usr/bin/env python3
"""新闻特征提供器接口定义。

定义训练域/策略域可依赖的“新闻与政策影响特征”抽象接口。
该接口必须保持零实现依赖：只定义协议，不导入 news 具体实现。

Author: AI Assistant
Date: 2025-12-17
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class INewsFeatureProvider(ABC):
    """新闻特征提供器接口。"""

    @abstractmethod
    def get_news_policy_impact(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
    ) -> dict[str, dict[str, float]]:
        """获取新闻/政策影响特征（按日切片）。

        Returns:
            示例：
                {
                    "YYYY-MM-DD": {"news_impact": 0.1, "policy_impact": -0.2},
                    ...
                }

        """
