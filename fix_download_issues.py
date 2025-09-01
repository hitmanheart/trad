#!/usr/bin/env python3
"""
股票数据下载问题修复脚本
用于诊断和修复股票数据下载中的常见问题
"""

import json
import sys

from datetime import datetime
from pathlib import Path

# 添加项目路径
sys.path.append("/app")

from core.data.data_update_service import DataUpdateService
from core.system_status import SystemStatus
from trad_data.data_cache import DataCache
from trad_data.data_manager import UnifiedDataManager
from trad_data.loader.data_source_manager import DataSourceManager


class DownloadFixer:
    def __init__(self):
        from config.config_manager import ConfigManager

        self.cm = ConfigManager()
        self.config = self.cm.get_config()
        self.dm = UnifiedDataManager()
        self.data_cache = DataCache.get_instance(self.config)
        self.system_status = SystemStatus()
        self.dsm = DataSourceManager(self.cm, self.data_cache)
        self.update_service = DataUpdateService(self.cm, self.dsm, self.data_cache, self.system_status)

    def check_system_status(self):
        """检查系统状态"""
        print("🔍 检查系统状态...")

        # 检查系统状态
        status = self.system_status.data_loading_status
        print(f"当前系统状态: {status}")

        # 检查metadata.json
        metadata_path = Path("/app/trad_data/unified/raw/stock/daily/metadata.json")
        if metadata_path.exists():
            with open(metadata_path, encoding="utf-8") as f:
                metadata = json.load(f)
            print(f"metadata.json内容: {json.dumps(metadata, indent=2, ensure_ascii=False)}")
        else:
            print("❌ metadata.json不存在")

    def check_data_directory(self):
        """检查数据目录"""
        print("\n📁 检查数据目录...")

        daily_path = Path("/app/trad_data/unified/raw/stock/daily")

        # 检查目录是否存在
        if not daily_path.exists():
            print(f"❌ 目录不存在: {daily_path}")
            daily_path.mkdir(parents=True, exist_ok=True)
            print(f"✅ 已创建目录: {daily_path}")

        # 统计实际CSV文件
        csv_files = list(daily_path.glob("*_daily.csv"))
        print(f"实际CSV文件数量: {len(csv_files)}")

        if csv_files:
            print("前5个CSV文件:")
            for f in csv_files[:5]:
                print(f"  - {f.name} ({f.stat().st_size} bytes)")

    def clear_all_caches(self):
        """清除所有缓存"""
        print("\n🧹 清除缓存...")

        # 清除Redis缓存
        try:
            import redis

            r = redis.Redis(host="redis", port=6379, decode_responses=True)
            keys = r.keys("*progress*")
            if keys:
                r.delete(*keys)
                print(f"✅ 已清除Redis进度缓存: {len(keys)}个键")
            else:
                print("ℹ️ Redis中无进度缓存")
        except Exception as e:
            print(f"⚠️ 清除Redis缓存失败: {e}")

        # 清除MongoDB缓存
        try:
            from pymongo import MongoClient

            mongo_config = self.config.get("cache.mongo", {})
            client = MongoClient(mongo_config.get("host", "mongo"), mongo_config.get("port", 27017))
            db = client["stock_data"]

            # 清除下载进度
            result = db["download_progress"].delete_many({})
            print(f"✅ 已清除MongoDB下载进度: {result.deleted_count}条记录")

            # 清除股票数据
            result = db["stock_daily"].delete_many({})
            print(f"✅ 已清除MongoDB股票数据: {result.deleted_count}条记录")

        except Exception as e:
            print(f"⚠️ 清除MongoDB缓存失败: {e}")

    def reset_metadata(self):
        """重置metadata.json"""
        print("\n🔄 重置metadata.json...")

        metadata_path = Path("/app/trad_data/unified/raw/stock/daily/metadata.json")

        # 获取股票池
        try:
            stocks = self.dsm.get_stock_pool()
            total_stocks = len(stocks)
            print(f"股票池总数: {total_stocks}")
        except Exception as e:
            print(f"❌ 获取股票池失败: {e}")
            total_stocks = 5743  # 默认值

        # 统计实际文件
        csv_files = list(Path("/app/trad_data/unified/raw/stock/daily").glob("*_daily.csv"))
        actual_downloaded = len(csv_files)

        # 创建新的metadata
        metadata = {
            "total_stocks": total_stocks,
            "downloaded_stocks": actual_downloaded,
            "last_update": datetime.now().isoformat(),
            "progress_percent": (actual_downloaded / total_stocks * 100) if total_stocks > 0 else 0,
            "status": "idle",
            "reset_time": datetime.now().isoformat(),
        }

        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

        print(f"✅ metadata.json已重置: {json.dumps(metadata, indent=2, ensure_ascii=False)}")

    def test_single_download(self, symbol="000001.SZ", days=30):
        """测试Tushare数据源下载"""
        print(f"\n🧪 测试Tushare数据源下载: {symbol}")

        # 使用更早的日期，确保有数据
        end_date = "20241231"
        start_date = "20241201"

        try:
            # 优先使用Tushare
            loader = self.dsm.get_loader("tushare")
            if not loader:
                print("⚠️ Tushare加载器不可用")
                return False

            print("使用Tushare数据源...")

            # Tushare需要正确的股票代码格式
            ts_code = symbol
            if not symbol.endswith((".SZ", ".SH")):
                if symbol.startswith(("000", "001", "002", "003", "300")):
                    ts_code = f"{symbol}.SZ"
                elif symbol.startswith("6"):
                    ts_code = f"{symbol}.SH"

            df = loader.load_stock_daily(ts_code, start_date, end_date)

            if df is not None and not df.empty:
                print(f"✅ Tushare成功: {len(df)} 条数据")
                print(f"  数据列: {list(df.columns)}")

                # 验证数据质量 - 检查实际列名
                date_col = "trade_date" if "trade_date" in df.columns else df.columns[0]
                price_cols = ["open", "high", "low", "close"]
                has_prices = all(col in df.columns for col in price_cols)

                if has_prices:
                    print(f"  数据范围: {df[date_col].min()} 至 {df[date_col].max()}")
                    print("✅ 数据格式正确")
                else:
                    print(f"⚠️ 价格列缺失: {[col for col in price_cols if col not in df.columns]}")

                # 保存到文件
                save_path = self.dm.save_stock_data(symbol, df, data_type="daily")
                print(f"✅ 已保存到: {save_path}")

                return True
            else:
                print("⚠️ Tushare返回空数据")
                return False

        except Exception as e:
            print(f"⚠️ Tushare下载失败: {e}")
            import traceback

            traceback.print_exc()
            return False

    def run_full_diagnosis(self):
        """运行完整诊断"""
        print("🚀 开始股票数据下载问题诊断与修复")
        print("=" * 50)

        self.check_system_status()
        self.check_data_directory()
        self.clear_all_caches()
        self.reset_metadata()

        # 测试单个下载
        success = self.test_single_download()

        print("\n" + "=" * 50)
        if success:
            print("✅ 诊断完成，系统已修复！")
            print("💡 现在可以重新开始股票数据下载")
        else:
            print("⚠️ 诊断完成，但单个下载测试失败")
            print("🔍 请检查数据源配置和网络连接")


if __name__ == "__main__":
    fixer = DownloadFixer()
    fixer.run_full_diagnosis()
