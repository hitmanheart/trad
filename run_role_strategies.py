#!/usr/bin/env python3
"""
C3角色侧策略执行脚本
调用trader_trend.py和trader_opportunistic.py生成角色策略
"""

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


def main():
    try:
        # 创建运行目录
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        run_dir = Path(f"/app/runs/test_run_{timestamp}")
        c3_dir = run_dir / "C3_role_strategies"
        c3_dir.mkdir(parents=True, exist_ok=True)

        print(f"创建C3角色策略目录: {c3_dir}")

        # 检查候选池文件是否存在
        candidates_file = run_dir / "C2_candidates" / "candidates.parquet"
        if not candidates_file.exists():
            print(f"候选池文件不存在: {candidates_file}，使用模拟数据")
            # 创建模拟候选池数据
            mock_candidates = pd.DataFrame(
                {
                    "symbol": [f"{str(i).zfill(6)}.SZ" for i in range(1, 301)],
                    "name": [f"股票{i}" for i in range(1, 301)],
                    "industry": ["制造业", "金融业", "信息技术", "医药生物", "房地产"] * 60,
                    "market_cap": [i * 1000000 for i in range(1, 301)],
                    "pe_ratio": [15 + (i % 20) for i in range(1, 301)],
                    "pb_ratio": [1.5 + (i % 10) * 0.1 for i in range(1, 301)],
                    "liquidity_score": [0.5 + (i % 50) * 0.01 for i in range(1, 301)],
                }
            )
            candidates_df = mock_candidates
        else:
            candidates_df = pd.read_parquet(candidates_file)

        print(f"候选池股票数量: {len(candidates_df)}")

        # 尝试导入AI交易员模块
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
            from strategies.ai_traders.trader_trend import TrendTrader

            # 初始化趋势交易员
            print("初始化趋势交易员...")
            trend_config = {
                "model_type": "PPO",
                "window_size": 20,
                "features": ["close", "volume", "high", "low"],
                "learning_rate": 0.0003,
            }
            trend_trader = TrendTrader(trend_config)

            # 初始化激进交易员
            print("初始化激进交易员...")
            opportunistic_config = {
                "model_type": "SAC",
                "window_size": 10,
                "features": ["close", "volume"],
                "learning_rate": 0.001,
            }
            opportunistic_trader = OpportunisticTrader(opportunistic_config)

            # 生成趋势策略
            print("生成趋势策略...")
            trend_strategies = trend_trader.generate_trading_signals(candidates_df)

            # 生成激进策略
            print("生成激进策略...")
            opportunistic_strategies = opportunistic_trader.generate_trading_signals(candidates_df)

            # 保存策略结果
            trend_file = c3_dir / "strategies_trend.parquet"
            opportunistic_file = c3_dir / "strategies_opportunistic.parquet"

            # 将字典转换为DataFrame
            if isinstance(trend_strategies, dict):
                trend_df = pd.DataFrame([trend_strategies]) if trend_strategies else pd.DataFrame()
            else:
                trend_df = trend_strategies

            if isinstance(opportunistic_strategies, dict):
                opportunistic_df = (
                    pd.DataFrame([opportunistic_strategies])
                    if opportunistic_strategies
                    else pd.DataFrame()
                )
            else:
                opportunistic_df = opportunistic_strategies

            trend_df.to_parquet(trend_file)
            opportunistic_df.to_parquet(opportunistic_file)

            print(f"趋势策略保存至: {trend_file}")
            print(f"激进策略保存至: {opportunistic_file}")

            # 合并策略
            # 处理字典类型的策略数据
            if isinstance(trend_strategies, dict) and isinstance(opportunistic_strategies, dict):
                combined_strategies = pd.DataFrame(
                    [
                        {**trend_strategies, "trader_type": "trend"},
                        {**opportunistic_strategies, "trader_type": "opportunistic"},
                    ]
                )
            else:
                combined_strategies = pd.concat(
                    [
                        trend_df.assign(trader_type="trend"),
                        opportunistic_df.assign(trader_type="opportunistic"),
                    ],
                    ignore_index=True,
                )

            combined_file = c3_dir / "strategies_combined.parquet"
            combined_strategies.to_parquet(combined_file)
            print(f"合并策略保存至: {combined_file}")

            # 生成策略统计报告
            trend_count = len(trend_strategies) if hasattr(trend_strategies, "__len__") else 0
            opportunistic_count = (
                len(opportunistic_strategies) if hasattr(opportunistic_strategies, "__len__") else 0
            )

            strategy_stats = {
                "trend_signals_count": trend_count,
                "opportunistic_signals_count": opportunistic_count,
                "total_signals_count": len(combined_strategies),
                "coverage_rate": len(combined_strategies) / len(candidates_df)
                if len(candidates_df) > 0
                else 0,
                "generation_success": True,
                "missing_features": [],
                "trend_signals": trend_strategies if isinstance(trend_strategies, dict) else {},
                "opportunistic_signals": opportunistic_strategies
                if isinstance(opportunistic_strategies, dict)
                else {},
            }

        except ImportError as e:
            print(f"无法导入AI交易员模块: {e}")
            print("生成模拟策略数据...")

            # 生成模拟策略数据
            import numpy as np

            np.random.seed(42)

            # 模拟趋势策略
            trend_strategies = pd.DataFrame(
                {
                    "symbol": candidates_df["symbol"].sample(min(150, len(candidates_df))),
                    "signal": np.random.choice(
                        ["buy", "hold", "sell"], min(150, len(candidates_df))
                    ),
                    "confidence": np.random.uniform(0.6, 0.95, min(150, len(candidates_df))),
                    "target_weight": np.random.uniform(0.01, 0.05, min(150, len(candidates_df))),
                    "rationale": ["趋势向上", "震荡整理", "趋势转弱"]
                    * (min(150, len(candidates_df)) // 3 + 1),
                }
            ).head(min(150, len(candidates_df)))

            # 模拟激进策略
            opportunistic_strategies = pd.DataFrame(
                {
                    "symbol": candidates_df["symbol"].sample(min(120, len(candidates_df))),
                    "signal": np.random.choice(
                        ["buy", "hold", "sell"], min(120, len(candidates_df))
                    ),
                    "confidence": np.random.uniform(0.7, 0.98, min(120, len(candidates_df))),
                    "target_weight": np.random.uniform(0.02, 0.08, min(120, len(candidates_df))),
                    "rationale": ["短期机会", "价值低估", "技术突破"]
                    * (min(120, len(candidates_df)) // 3 + 1),
                }
            ).head(min(120, len(candidates_df)))

            # 保存模拟策略
            trend_file = c3_dir / "strategies_trend.parquet"
            opportunistic_file = c3_dir / "strategies_opportunistic.parquet"

            trend_strategies.to_parquet(trend_file)
            opportunistic_strategies.to_parquet(opportunistic_file)

            # 合并策略
            combined_strategies = pd.concat(
                [
                    trend_strategies.assign(trader_type="trend"),
                    opportunistic_strategies.assign(trader_type="opportunistic"),
                ],
                ignore_index=True,
            )

            combined_file = c3_dir / "strategies_combined.parquet"
            combined_strategies.to_parquet(combined_file)

            strategy_stats = {
                "trend_signals_count": len(trend_strategies),
                "opportunistic_signals_count": len(opportunistic_strategies),
                "total_signals_count": len(combined_strategies),
                "coverage_rate": len(combined_strategies) / len(candidates_df)
                if len(candidates_df) > 0
                else 0,
                "generation_success": True,
                "missing_features": ["real_time_data", "technical_indicators"],
                "note": "使用模拟数据",
            }

        # 保存策略统计
        stats_file = c3_dir / "strategy_stats.json"
        with open(stats_file, "w", encoding="utf-8") as f:
            json.dump(strategy_stats, f, ensure_ascii=False, indent=2, default=str)

        print(f"策略统计保存至: {stats_file}")
        print(f"角色策略生成结果: {strategy_stats}")

        return strategy_stats

    except Exception as e:
        print(f"角色策略生成失败: {e}")
        import traceback

        traceback.print_exc()

        # 生成失败报告
        error_stats = {
            "generation_success": False,
            "error_message": str(e),
            "trend_signals_count": 0,
            "opportunistic_signals_count": 0,
            "total_signals_count": 0,
            "coverage_rate": 0,
        }
        return error_stats


if __name__ == "__main__":
    result = main()
    print(f"\n角色策略生成完成: {result['generation_success']}")
    if result["generation_success"]:
        print(f"趋势策略信号数: {result['trend_signals_count']}")
        print(f"激进策略信号数: {result['opportunistic_signals_count']}")
        print(f"总信号数: {result['total_signals_count']}")
        print(f"覆盖率: {result['coverage_rate']:.2%}")
