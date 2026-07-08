# 路径：tests/ui/test_stock_pool_stats_page.py
# 文件：test_stock_pool_stats_page.py
# 职责：回归测试：基础股票池页面渲染不应触发 DataFrame truthiness 异常。

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd


def test_stock_pool_stats_page_render_content_no_dataframe_truthiness() -> None:
    from zui.pages.stock_pool_stats_page import StockPoolStatsPage

    light_df = pd.DataFrame({"symbol": ["000001.SZ"]})
    full_df = pd.DataFrame()

    with patch("zui.pages.stock_pool_stats_page.st") as mock_st:
        # 关键：session_state 中存在 DataFrame 时，render_content 不应触发其布尔判断
        mock_st.session_state = {
            "sp_light_df": light_df,
            "sp_full_df": full_df,
        }

        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_st.button.return_value = False

        expander_cm = MagicMock()
        expander_cm.__enter__.return_value = expander_cm
        expander_cm.__exit__.return_value = False
        mock_st.expander.return_value = expander_cm

        page = StockPoolStatsPage()
        with patch.object(
            page,
            "_get_stock_pool_context",
            return_value={
                "stock_pool_config": {},
                "stock_basic_sources": [],
                "data_loader_ready": False,
                "data_loader_methods": {},
            },
        ):
            page.render_content()
            assert mock_st.expander.called
