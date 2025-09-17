#!/usr/bin/env python3
"""
C5 风控检查脚本
基于C4融合计划进行风控验证，生成风控后的交易计划
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


def load_fusion_plan(c4_dir: Path) -> pd.DataFrame:
    """加载C4融合计划"""
    plan_file = c4_dir / "plan.parquet"
    if not plan_file.exists():
        raise FileNotFoundError(f"融合计划文件不存在: {plan_file}")

    plan_df = pd.read_parquet(plan_file)
    print(f"加载融合计划: {len(plan_df)} 条记录")
    return plan_df


def get_mock_positions() -> dict[str, float]:
    """获取模拟当前持仓"""
    # 模拟一些现有持仓
    positions = {
        "000001.SZ": 0.05,  # 平安银行 5%
        "000002.SZ": 0.03,  # 万科A 3%
        "600000.SH": 0.04,  # 浦发银行 4%
        "600036.SH": 0.02,  # 招商银行 2%
    }
    return positions


def get_mock_cash_info() -> dict[str, float]:
    """获取模拟现金信息"""
    return {
        "total_cash": 1000000.0,  # 总现金100万
        "available_cash": 850000.0,  # 可用现金85万
        "frozen_cash": 150000.0,  # 冻结现金15万
        "total_market_value": 500000.0,  # 总市值50万
    }


def apply_position_limits(
    plan_df: pd.DataFrame, current_positions: dict[str, float]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """应用持仓限制"""
    risk_rejects: list[dict[str, Any]] = []

    # 单个股票持仓限制（不超过10%）
    max_single_position = 0.10

    # 行业集中度限制（模拟）
    # 注释掉未使用的变量max_sector_exposure
    # max_sector_exposure = 0.30

    for idx, row in plan_df.iterrows():
        symbol = row["symbol"]
        target_weight = row["target_weight"]
        current_weight = current_positions.get(symbol, 0.0)

        # 检查单个股票持仓限制
        if target_weight > max_single_position:
            risk_rejects.append(
                {
                    "symbol": symbol,
                    "rule": "single_position_limit",
                    "original_weight": target_weight,
                    "limit": max_single_position,
                    "reason": f"目标权重{target_weight:.2%}超过单股限制{max_single_position:.2%}",
                }
            )
            plan_df.at[idx, "target_weight"] = max_single_position
            plan_df.at[idx, "rationale"] += f" [风控调整: 限制至{max_single_position:.2%}]"

        # 检查最小交易金额（避免过小交易）
        min_trade_amount = 10000  # 最小交易金额1万元
        cash_info = get_mock_cash_info()
        trade_amount = abs(target_weight - current_weight) * cash_info["total_market_value"]

        if trade_amount < min_trade_amount and target_weight != current_weight:
            risk_rejects.append(
                {
                    "symbol": symbol,
                    "rule": "min_trade_amount",
                    "trade_amount": trade_amount,
                    "limit": min_trade_amount,
                    "reason": f"交易金额{trade_amount:.0f}元低于最小限制{min_trade_amount}元",
                }
            )
            # 如果交易金额太小，保持当前权重
            plan_df.at[idx, "target_weight"] = current_weight
            plan_df.at[idx, "action"] = "hold"
            plan_df.at[idx, "rationale"] += " [风控调整: 交易金额过小，保持现状]"

    return plan_df, risk_rejects


def apply_cash_limits(
    plan_df: pd.DataFrame, cash_info: dict[str, float]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """应用现金限制"""
    risk_rejects: list[dict[str, Any]] = []

    # 计算需要的总现金
    buy_positions = plan_df[plan_df["action"] == "buy"]
    total_buy_weight = buy_positions["target_weight"].sum()
    total_portfolio_value = cash_info["total_cash"] + cash_info["total_market_value"]
    required_cash = total_buy_weight * total_portfolio_value

    # 检查现金充足性
    available_cash = cash_info["available_cash"]
    if required_cash > available_cash:
        # 按比例缩减买入订单
        scale_factor = available_cash / required_cash * 0.95  # 留5%缓冲

        for idx, row in plan_df.iterrows():
            if row["action"] == "buy":
                original_weight = row["target_weight"]
                scaled_weight = original_weight * scale_factor

                risk_rejects.append(
                    {
                        "symbol": row["symbol"],
                        "rule": "cash_limit",
                        "original_weight": original_weight,
                        "scaled_weight": scaled_weight,
                        "scale_factor": scale_factor,
                        "reason": f"现金不足，按{scale_factor:.2%}比例缩减买入",
                    }
                )

                plan_df.at[idx, "target_weight"] = scaled_weight
                plan_df.at[idx, "rationale"] += f" [风控调整: 现金限制，缩减至{scaled_weight:.2%}]"

    return plan_df, risk_rejects


def apply_risk_concentration_limits(
    plan_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """应用风险集中度限制"""
    risk_rejects: list[dict[str, Any]] = []

    # 总持仓限制（不超过95%）
    max_total_position = 0.95
    total_weight = plan_df["target_weight"].sum()

    if total_weight > max_total_position:
        scale_factor = max_total_position / total_weight

        for idx, row in plan_df.iterrows():
            original_weight = row["target_weight"]
            scaled_weight = original_weight * scale_factor

            risk_rejects.append(
                {
                    "symbol": row["symbol"],
                    "rule": "total_position_limit",
                    "original_weight": original_weight,
                    "scaled_weight": scaled_weight,
                    "scale_factor": scale_factor,
                    "reason": f"总持仓{total_weight:.2%}超限，按{scale_factor:.2%}缩减",
                }
            )

            plan_df.at[idx, "target_weight"] = scaled_weight
            plan_df.at[idx, "rationale"] += f" [风控调整: 总仓位限制，缩减至{scaled_weight:.2%}]"

    # 活跃股票数量限制（不超过50只）
    max_active_stocks = 50
    active_stocks = plan_df[plan_df["target_weight"] > 0.005]  # 权重大于0.5%的视为活跃

    if len(active_stocks) > max_active_stocks:
        # 按权重排序，保留前50只
        top_stocks = active_stocks.nlargest(max_active_stocks, "target_weight")

        for idx, row in plan_df.iterrows():
            if row["target_weight"] > 0.005 and idx not in top_stocks.index:
                risk_rejects.append(
                    {
                        "symbol": row["symbol"],
                        "rule": "max_active_stocks",
                        "original_weight": row["target_weight"],
                        "reason": f"活跃股票数量超过{max_active_stocks}只限制，被过滤",
                    }
                )

                plan_df.at[idx, "target_weight"] = 0.0
                plan_df.at[idx, "action"] = "hold"
                plan_df.at[idx, "rationale"] += " [风控调整: 活跃股票数量限制]"

    return plan_df, risk_rejects


def generate_risk_stats(
    plan_df: pd.DataFrame, risk_rejects: list[dict[str, Any]]
) -> dict[str, Any]:
    """生成风控统计报告"""
    stats: dict[str, Any] = {
        "timestamp": datetime.now().isoformat(),
        "total_symbols": len(plan_df),
        "active_symbols": len(plan_df[plan_df["target_weight"] > 0]),
        "total_weight_after_risk": float(plan_df["target_weight"].sum()),
        "action_distribution_after_risk": {
            "buy": int((plan_df["action"] == "buy").sum()),
            "hold": int((plan_df["action"] == "hold").sum()),
            "sell": int((plan_df["action"] == "sell").sum()),
        },
        "weight_stats_after_risk": {
            "mean_weight": float(plan_df["target_weight"].mean()),
            "max_weight": float(plan_df["target_weight"].max()),
            "min_weight": float(plan_df[plan_df["target_weight"] > 0]["target_weight"].min())
            if (plan_df["target_weight"] > 0).any()
            else 0.0,
        },
        "risk_rejections": {"total_rejections": len(risk_rejects), "by_rule": {}},
        "risk_check_passed": True,
    }

    # 统计各类风控规则的触发次数
    rejection_stats = stats["risk_rejections"]
    rule_stats = rejection_stats["by_rule"]

    for reject in risk_rejects:
        rule = reject["rule"]
        if rule not in rule_stats:
            rule_stats[rule] = 0
        rule_stats[rule] += 1

    return stats


def main():
    # 获取最新的test_run目录
    test_run_dir = Path("/app/runs")
    latest_run = sorted(test_run_dir.glob("test_run_*"))[-1]

    c4_dir = latest_run / "C4_arbiter"
    c5_dir = latest_run / "C5_risk"
    c5_dir.mkdir(parents=True, exist_ok=True)

    print("开始C5风控检查任务")
    print("输入目录:", str(c4_dir))
    print("输出目录:", str(c5_dir))

    # 加载融合计划
    try:
        plan_df = load_fusion_plan(c4_dir)
    except FileNotFoundError as e:
        print(f"错误: {e}")
        return False

    # 获取当前持仓和现金信息
    current_positions = get_mock_positions()
    cash_info = get_mock_cash_info()

    print(f"\n当前持仓: {len(current_positions)} 只股票")
    print(f"可用现金: {cash_info['available_cash']:,.0f} 元")

    all_risk_rejects = []

    # 应用持仓限制
    print("\n应用持仓限制...")
    plan_df, position_rejects = apply_position_limits(plan_df, current_positions)
    all_risk_rejects.extend(position_rejects)

    # 应用现金限制
    print("应用现金限制...")
    plan_df, cash_rejects = apply_cash_limits(plan_df, cash_info)
    all_risk_rejects.extend(cash_rejects)

    # 应用风险集中度限制
    print("应用风险集中度限制...")
    plan_df, concentration_rejects = apply_risk_concentration_limits(plan_df)
    all_risk_rejects.extend(concentration_rejects)

    # 保存风控后的计划
    plan_after_risk_file = c5_dir / "plan_after_risk.parquet"
    plan_df.to_parquet(plan_after_risk_file, index=False)
    print(f"\n风控后计划保存至: {plan_after_risk_file}")

    # 保存风控拒绝日志
    risk_reject_log_file = c5_dir / "risk_reject_log.json"
    with open(risk_reject_log_file, "w", encoding="utf-8") as f:
        json.dump(all_risk_rejects, f, ensure_ascii=False, indent=2)
    print(f"风控拒绝日志保存至: {risk_reject_log_file}")

    # 生成风控统计报告
    risk_stats = generate_risk_stats(plan_df, all_risk_rejects)
    risk_stats_file = c5_dir / "risk_stats.json"
    with open(risk_stats_file, "w", encoding="utf-8") as f:
        json.dump(risk_stats, f, ensure_ascii=False, indent=2)
    print(f"风控统计保存至: {risk_stats_file}")

    # 打印结果摘要
    print("\nC5风控检查完成")
    print("风控结果摘要:")
    print(f"- 总股票数: {risk_stats['total_symbols']}")
    print(f"- 活跃股票数: {risk_stats['active_symbols']}")
    print(f"- 风控后总权重: {risk_stats['total_weight_after_risk']:.1%}")
    print(f"- 买入信号: {risk_stats['action_distribution_after_risk']['buy']}")
    print(f"- 持有信号: {risk_stats['action_distribution_after_risk']['hold']}")
    print(f"- 卖出信号: {risk_stats['action_distribution_after_risk']['sell']}")
    print(f"- 风控拒绝次数: {risk_stats['risk_rejections']['total_rejections']}")

    rejection_stats = risk_stats["risk_rejections"]
    if rejection_stats["by_rule"]:
        print("- 风控规则触发统计:")
        for rule, count in rejection_stats["by_rule"].items():
            print(f"  * {rule}: {count} 次")

    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
