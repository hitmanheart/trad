"""兼容性重定向文件
为了保持向后兼容，此文件重定向到新位置的数据质量仪表板
"""

import os
import sys

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 导入并执行新位置的页面
try:
    # 导入新位置的模块
    import importlib.util

    new_path = os.path.join(os.path.dirname(__file__), "zui", "pages", "data_quality_dashboard.py")
    spec = importlib.util.spec_from_file_location("data_quality_dashboard", new_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

except Exception as e:
    import streamlit as st
    st.error(f"页面重定向失败: {e}")
    st.info("数据质量仪表板已迁移到 zui/pages/data_quality_dashboard.py")
    st.info("请更新您的访问路径或直接访问新位置的文件")
