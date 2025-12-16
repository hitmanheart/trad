#!/usr/bin/env python3
"""OpponentAnalyzer价格数据分析功能测试

专注测试新实现的价格数据分析功能：
1. _get_price_data - 价格数据获取
2. _analyze_technical_pattern - 技术形态分析
3. _calculate_price_change - 价格变化计算
"""

import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

import logging
from datetime import datetime, timedelta

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_price_data_获取():
    """测试价格数据获取功能"""
    from strategies.opponent_analyzer import OpponentAnalyzer

    logger.info("=" * 80)
    logger.info("测试1: _get_price_data - 价格数据获取")
    logger.info("=" * 80)

    analyzer = OpponentAnalyzer()

    # 测试股票
    test_symbols = ["600519.SH", "000001.SZ", "000002.SZ"]

    results = []
    for symbol in test_symbols:
        try:
            price_data = analyzer._get_price_data(symbol, days=20)

            if price_data is not None and not price_data.empty:
                result = {
                    "symbol": symbol,
                    "status": "success",
                    "rows": len(price_data),
                    "columns": list(price_data.columns),
                    "date_range": f"{price_data.index[0]} to {price_data.index[-1]}" if len(price_data) > 0 else "N/A",
                    "has_required_fields": all(col in price_data.columns for col in ['open', 'high', 'low', 'close', 'volume'])
                }
                logger.info(f"✅ [{symbol}] 成功获取{len(price_data)}天数据")
            else:
                result = {
                    "symbol": symbol,
                    "status": "failed",
                    "error": "数据为空"
                }
                logger.warning(f"❌ [{symbol}] 获取数据失败")

            results.append(result)

        except Exception as e:
            logger.error(f"❌ [{symbol}] 测试失败: {e}")
            results.append({
                "symbol": symbol,
                "status": "error",
                "error": str(e)
            })

    # 统计
    success_count = sum(1 for r in results if r.get("status") == "success")
    logger.info(f"\n测试结果: {success_count}/{len(results)} 成功")

    return results


def test_technical_pattern_分析():
    """测试技术形态分析功能"""
    from strategies.opponent_analyzer import OpponentAnalyzer

    logger.info("\n" + "=" * 80)
    logger.info("测试2: _analyze_technical_pattern - 技术形态分析")
    logger.info("=" * 80)

    analyzer = OpponentAnalyzer()

    # 测试股票
    test_symbols = ["600519.SH", "000001.SZ"]

    results = []
    for symbol in test_symbols:
        try:
            # 先获取价格数据
            price_data = analyzer._get_price_data(symbol, days=20)

            if price_data is None or price_data.empty:
                logger.warning(f"⚠️  [{symbol}] 无价格数据，跳过")
                continue

            # 分析技术形态
            tech_pattern = analyzer._analyze_technical_pattern(price_data)

            result = {
                "symbol": symbol,
                "status": "success",
                "pattern": tech_pattern,
                "has_required_fields": all(
                    key in tech_pattern
                    for key in ["breakout_signal", "next_day_retreat", "volume_surge", "trend"]
                )
            }

            logger.info(f"✅ [{symbol}] 技术形态分析完成:")
            logger.info(f"   - 突破信号: {tech_pattern.get('breakout_signal')}")
            logger.info(f"   - 次日回撤: {tech_pattern.get('next_day_retreat')}")
            logger.info(f"   - 成交量异常: {tech_pattern.get('volume_surge')}")
            logger.info(f"   - 价格趋势: {tech_pattern.get('trend')}")

            results.append(result)

        except Exception as e:
            logger.error(f"❌ [{symbol}] 测试失败: {e}", exc_info=True)
            results.append({
                "symbol": symbol,
                "status": "error",
                "error": str(e)
            })

    # 统计
    success_count = sum(1 for r in results if r.get("status") == "success")
    logger.info(f"\n测试结果: {success_count}/{len(results)} 成功")

    return results


def test_price_change_计算():
    """测试价格变化计算功能"""
    from strategies.opponent_analyzer import OpponentAnalyzer

    logger.info("\n" + "=" * 80)
    logger.info("测试3: _calculate_price_change - 价格变化计算")
    logger.info("=" * 80)

    analyzer = OpponentAnalyzer()

    # 测试股票
    test_symbols = ["600519.SH", "000001.SZ"]

    results = []
    for symbol in test_symbols:
        try:
            # 先获取价格数据
            price_data = analyzer._get_price_data(symbol, days=20)

            if price_data is None or price_data.empty:
                logger.warning(f"⚠️  [{symbol}] 无价格数据，跳过")
                continue

            # 测试不同周期的价格变化
            test_periods = [5, 10, 20]
            period_results = {}

            for days in test_periods:
                price_change = analyzer._calculate_price_change(price_data, days)
                period_results[f"{days}d"] = price_change
                logger.info(f"   - {days}天涨跌幅: {price_change:.2%}")

            result = {
                "symbol": symbol,
                "status": "success",
                "price_changes": period_results
            }

            logger.info(f"✅ [{symbol}] 价格变化计算完成")

            results.append(result)

        except Exception as e:
            logger.error(f"❌ [{symbol}] 测试失败: {e}", exc_info=True)
            results.append({
                "symbol": symbol,
                "status": "error",
                "error": str(e)
            })

    # 统计
    success_count = sum(1 for r in results if r.get("status") == "success")
    logger.info(f"\n测试结果: {success_count}/{len(results)} 成功")

    return results


def main():
    """主函数 - 运行所有测试"""
    logger.info("\n" + "=" * 80)
    logger.info("OpponentAnalyzer价格数据分析功能测试套件")
    logger.info("=" * 80)
    logger.info("测试目标:")
    logger.info("1. 验证价格数据获取功能 (_get_price_data)")
    logger.info("2. 验证技术形态分析功能 (_analyze_technical_pattern)")
    logger.info("3. 验证价格变化计算功能 (_calculate_price_change)")
    logger.info("=" * 80)

    all_results = {}

    # 测试1: 价格数据获取
    all_results["price_data"] = test_price_data_获取()

    # 测试2: 技术形态分析
    all_results["technical_pattern"] = test_technical_pattern_分析()

    # 测试3: 价格变化计算
    all_results["price_change"] = test_price_change_计算()

    # 总结
    logger.info("\n" + "=" * 80)
    logger.info("测试总结")
    logger.info("=" * 80)

    for test_name, results in all_results.items():
        if results:
            success_count = sum(1 for r in results if r.get("status") == "success")
            total = len(results)
            status = "✅ PASS" if success_count == total else "⚠️  PARTIAL" if success_count > 0 else "❌ FAIL"
            logger.info(f"{status} {test_name}: {success_count}/{total}")

    logger.info("=" * 80)
    logger.info("\n✨ 测试完成！")
    logger.info("\n建议下一步:")
    logger.info("1. 如果价格数据获取成功，可以进行完整的OpponentAnalyzer集成测试")
    logger.info("2. 如果技术形态识别准确，可以结合资金流数据进行回测")
    logger.info("3. 收集更多真实案例，优化技术形态识别算法")

    return all_results


if __name__ == "__main__":
    main()
