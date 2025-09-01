#!/usr/bin/env python3
"""
数据完整性检查与修复工具
功能：检测缺失/损坏的股票数据，支持自动修复回补
"""

import json
import logging

from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd


class DataIntegrityChecker:
    """数据完整性检查器"""

    def __init__(self, data_dir: str = "/app/trad_data/unified/raw/stock/daily"):
        self.data_dir = Path(data_dir)
        self.logger = logging.getLogger(__name__)

    def check_all_stocks_integrity(self) -> Dict:
        """检查所有股票数据完整性"""
        results = {
            "total_stocks": 0,
            "healthy_stocks": 0,
            "missing_stocks": [],
            "corrupted_stocks": [],
            "incomplete_stocks": [],
            "summary": {},
        }

        # 获取预期股票列表
        expected_stocks = self._get_expected_stock_list()
        results["total_stocks"] = len(expected_stocks)

        # 检查每个股票
        for stock_code in expected_stocks:
            status = self._check_single_stock(stock_code)
            if status["status"] == "healthy":
                results["healthy_stocks"] += 1
            elif status["status"] == "missing":
                results["missing_stocks"].append(stock_code)
            elif status["status"] == "corrupted":
                results["corrupted_stocks"].append(stock_code)
            elif status["status"] == "incomplete":
                results["incomplete_stocks"].append(stock_code)

        results["summary"] = {
            "healthy_rate": results["healthy_stocks"] / results["total_stocks"] * 100,
            "missing_count": len(results["missing_stocks"]),
            "corrupted_count": len(results["corrupted_stocks"]),
            "incomplete_count": len(results["incomplete_stocks"]),
        }

        return results

    def _check_single_stock(self, stock_code: str) -> Dict:
        """检查单个股票数据完整性"""
        file_path = self.data_dir / f"{stock_code}_daily.csv"

        if not file_path.exists():
            return {"status": "missing", "stock_code": stock_code}

        try:
            df = pd.read_csv(file_path)

            # 基础检查
            if df.empty or len(df) < 10:
                return {"status": "incomplete", "stock_code": stock_code, "reason": "数据太少"}

            # 必要字段检查
            required_cols = ["trade_date", "open", "high", "low", "close", "vol"]
            missing_cols = [col for col in required_cols if col not in df.columns]
            if missing_cols:
                return {"status": "corrupted", "stock_code": stock_code, "reason": f"缺失字段: {missing_cols}"}

            # 数据质量检查
            null_ratio = df.isnull().sum().sum() / (len(df) * len(df.columns))
            if null_ratio > 0.3:
                return {"status": "corrupted", "stock_code": stock_code, "reason": f"空值率过高: {null_ratio:.2%}"}

            # 日期范围检查
            df["trade_date"] = pd.to_datetime(df["trade_date"])
            date_range = (df["trade_date"].max() - df["trade_date"].min()).days

            if date_range < 365:  # 少于1年数据
                return {"status": "incomplete", "stock_code": stock_code, "reason": f"数据时间范围不足: {date_range}天"}

            # 价格异常检查
            price_cols = ["open", "high", "low", "close"]
            for col in price_cols:
                if col in df.columns and (df[col] <= 0).any():
                    return {"status": "corrupted", "stock_code": stock_code, "reason": f"价格异常: {col}列存在负值"}

            return {
                "status": "healthy",
                "stock_code": stock_code,
                "data_points": len(df),
                "date_range": date_range,
                "latest_date": df["trade_date"].max().strftime("%Y-%m-%d"),
            }

        except Exception as e:
            return {"status": "corrupted", "stock_code": stock_code, "reason": f"文件读取错误: {e!s}"}

    def _get_expected_stock_list(self) -> List[str]:
        """获取预期股票列表"""
        # 从股票池管理器获取
        try:
            import sys

            sys.path.append("/app")
            from trad_data.stock_pool_manager import StockPoolManager

            stock_pool = StockPoolManager()
            stocks = stock_pool.get_all_stocks()
            return [stock["ts_code"] for stock in stocks]
        except Exception:
            # 回退到从metadata.json获取
            metadata_path = self.data_dir / "metadata.json"
            if metadata_path.exists():
                with open(metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)
                    return metadata.get("all_stocks", [])
            else:
                # 默认A股股票列表（简化版）
                return [f"{i:06d}.SZ" for i in range(1, 3000)] + [f"{i:06d}.SH" for i in range(1, 3000)]

    def generate_repair_plan(self, integrity_results: Dict) -> Dict:
        """生成修复计划"""
        repair_plan = {
            "missing_stocks": integrity_results["missing_stocks"],
            "corrupted_stocks": integrity_results["corrupted_stocks"],
            "incomplete_stocks": integrity_results["incomplete_stocks"],
            "repair_commands": [],
        }

        # 为缺失股票生成下载命令
        for stock_code in repair_plan["missing_stocks"]:
            repair_plan["repair_commands"].append(
                {
                    "type": "download",
                    "stock_code": stock_code,
                    "start_date": "2021-01-01",
                    "end_date": datetime.now().strftime("%Y-%m-%d"),
                }
            )

        # 为损坏股票生成重新下载命令
        for stock_code in repair_plan["corrupted_stocks"]:
            repair_plan["repair_commands"].append(
                {
                    "type": "redownload",
                    "stock_code": stock_code,
                    "reason": "数据损坏",
                    "start_date": "2021-01-01",
                    "end_date": datetime.now().strftime("%Y-%m-%d"),
                }
            )

        # 为不完整股票生成补全命令
        for stock_code in repair_plan["incomplete_stocks"]:
            repair_plan["repair_commands"].append(
                {
                    "type": "complete",
                    "stock_code": stock_code,
                    "reason": "数据不完整",
                    "start_date": "2021-01-01",
                    "end_date": datetime.now().strftime("%Y-%m-%d"),
                }
            )

        return repair_plan

    def execute_repair(self, repair_plan: Dict) -> Dict:
        """执行修复计划"""
        results = {
            "total_repair_tasks": len(repair_plan["repair_commands"]),
            "successful_repairs": 0,
            "failed_repairs": [],
            "repair_log": [],
        }

        for command in repair_plan["repair_commands"]:
            try:
                success = self._download_stock_data(command["stock_code"], command["start_date"], command["end_date"])

                if success:
                    results["successful_repairs"] += 1
                    results["repair_log"].append(f"✅ {command['type']} {command['stock_code']} 成功")
                else:
                    results["failed_repairs"].append(command["stock_code"])
                    results["repair_log"].append(f"❌ {command['type']} {command['stock_code']} 失败")

            except Exception as e:
                results["failed_repairs"].append(command["stock_code"])
                results["repair_log"].append(f"❌ {command['type']} {command['stock_code']} 错误: {e!s}")

        return results

    def _download_stock_data(self, stock_code: str, start_date: str, end_date: str) -> bool:
        """下载单个股票数据"""
        try:
            import sys

            sys.path.append("/app")
            from services.data_update_service import DataUpdateService

            service = DataUpdateService()
            success = service._download_single_stock(stock_code, start_date, end_date)
            return success
        except Exception as e:
            self.logger.error(f"下载股票 {stock_code} 失败: {e}")
            return False


def main():
    """主函数"""
    print("🔍 数据完整性检查与修复工具")
    print("=" * 50)

    checker = DataIntegrityChecker()

    # 1. 检查完整性
    print("📊 正在检查数据完整性...")
    integrity_results = checker.check_all_stocks_integrity()

    print(f"总股票数: {integrity_results['total_stocks']}")
    print(f"健康股票: {integrity_results['healthy_stocks']} ({integrity_results['summary']['healthy_rate']:.1f}%)")
    print(f"缺失股票: {len(integrity_results['missing_stocks'])}")
    print(f"损坏股票: {len(integrity_results['corrupted_stocks'])}")
    print(f"不完整股票: {len(integrity_results['incomplete_stocks'])}")

    # 2. 生成修复计划
    if any(
        [
            integrity_results["missing_stocks"],
            integrity_results["corrupted_stocks"],
            integrity_results["incomplete_stocks"],
        ]
    ):
        print("\n🔧 生成修复计划...")
        repair_plan = checker.generate_repair_plan(integrity_results)

        print(f"需要修复任务: {len(repair_plan['repair_commands'])}")

        # 3. 执行修复
        user_input = input("是否执行修复？(y/N): ")
        if user_input.lower() == "y":
            print("\n⚙️  开始执行修复...")
            repair_results = checker.execute_repair(repair_plan)

            print("\n修复完成:")
            print(f"成功: {repair_results['successful_repairs']}")
            print(f"失败: {len(repair_results['failed_repairs'])}")

            for log in repair_results["repair_log"]:
                print(log)
        else:
            print("修复已取消")
    else:
        print("\n✅ 所有股票数据完整，无需修复")


if __name__ == "__main__":
    main()
