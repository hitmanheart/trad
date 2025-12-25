#!/usr/bin/env python3
"""轻量健康检查脚本（从 runtime_data 迁移而来）。

用途：
- 在 CI / 本地环境中快速验证若干关键模块能否正常导入；
- 尝试初始化 DataDownloadWebService 并获取今日状态；
- 验证新闻下载相关模块的导入与实例化。

注意：
- 本脚本不依赖 runtime_data 目录位置，运行前确保项目根目录已挂载到 /app（容器内），
  或当前工作目录为项目根（本地）。
"""

import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

# 将项目根目录加入搜索路径
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

failed: list[dict[str, str]] = []

# 1) 直接按文件路径加载 simplified_download_tab，避免包级 __init__ 引入重依赖
try:
    sdt_path = (
        PROJECT_ROOT
        / "zui"
        / "pages"
        / "data_management_page_modules"
        / "simplified_download_tab.py"
    )
    spec = importlib.util.spec_from_file_location("simplified_download_tab", sdt_path)
    if spec is not None and spec.loader is not None:
        m: ModuleType = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)  # type: ignore[arg-type]
    else:
        raise RuntimeError("Failed to create module spec")
except Exception as e:  # noqa: BLE001
    failed.append({"module": "simplified_download_tab (file-load)", "error": str(e)})

# 2) 正常导入 WebService 及相关依赖模块
modules = [
    "zservices.data.data_download_web_service",
    "zservices.trading.calendar_service",
    "zservices.data.download_coordinator",
    "zservices.data.adapters.generic_tushare_adapter",
    "zservices.data.adapters.tushare_stock_basic_adapter",
    "zservices.data.adapters.tushare_calendar_adapter",
]

for mname in modules:
    try:
        importlib.import_module(mname)
    except Exception as e:  # noqa: BLE001
        failed.append({"module": mname, "error": str(e)})

# 尝试初始化 WebService 并读取今日状态以验证基本运行不抛错
svc_status: dict[str, object] = {}
try:
    from zservices.data.data_download_web_service import get_web_service

    svc = get_web_service()
    svc_status = svc.get_today_status()
except Exception as e:  # noqa: BLE001
    failed.append({"module": "DataDownloadWebService:init", "error": str(e)})

# 3) 轻量验证新闻下载相关模块的导入与实例化（不触发真实下载）
try:
    from zservices.data.handlers.news_data_processor import NewsDataProcessor
    from zservices.data.news_data_downloader import NewsDataDownloader

    _nd = NewsDataDownloader()
    _np = NewsDataProcessor()
except Exception as e:  # noqa: BLE001
    failed.append({"module": "news_data_pipeline", "error": str(e)})

print("OK" if not failed else "FAIL")
print(json.dumps({"failed": failed, "svc_status": svc_status}, ensure_ascii=False))
