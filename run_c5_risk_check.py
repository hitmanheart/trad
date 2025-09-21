#!/usr/bin/env python3
"""
C5 风险检查引擎：基于C4融合计划执行风险验证，生成风险调整后的交易计划
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


def load_fusion_plan(c4_dir: Path) -> pd.DataFrame:
    "å è½½C4èåè®å"
    plan_file = c4_dir / "plan.parquet"
    if not plan_file.exists():
        raise FileNotFoundError(f"èåè®åæä»¶ä¸å­å? {plan_file}")

    plan_df = pd.read_parquet(plan_file)
    print(f"加载融合计划: {len(plan_df)} 条记录")
    return plan_df


def get_mock_positions() -> dict[str, float]:
    "获取模拟持仓数据"
    # 模拟一些持仓数据
    positions = {
        "000001.SZ": 0.05,  # å¹³å®é¶è 5%
        "000002.SZ": 0.03,  # ä¸ç§A 3%
        "600000.SH": 0.04,  # æµ¦åé¶è 4%
        "600036.SH": 0.02,  # æåé¶è 2%
    }
    return positions


def get_mock_cash_info() -> dict[str, float]:
    "获取模拟现金信息"
    return {
        "total_cash": 1000000.0,  # 总现金100万
        "available_cash": 850000.0,  # 可用现金85万
        "frozen_cash": 150000.0,  # 冻结现金15万
        "total_market_value": 500000.0,  # 总市值50万
    }


def apply_position_limits(
    plan_df: pd.DataFrame, current_positions: dict[str, float]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    "åºç¨æä»éå¶"
    risk_rejects: list[dict[str, Any]] = []

    # åä¸ªèç¥¨æä»éå¶ï¼ä¸è¶è10%ï¼?    max_single_position = 0.10

    # èä¸éä¸­åº¦éå¶ï¼æ¨æï¼?    # æ³¨éææªä½ç¨çåémax_sector_exposure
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
                    "reason": f"ç®æ æé{target_weight:.2%}è¶èåèéå¶{max_single_position:.2%}",
                }
            )
            plan_df.at[idx, "target_weight"] = max_single_position
            plan_df.at[idx, "rationale"] += f" [é£æ§è°æ´: éå¶è³{max_single_position:.2%}]"

        # æ£æ¥æå°äº¤æéé¢ï¼éåèå°äº¤æï¼?        min_trade_amount = 10000  # æå°äº¤æéé¢?ä¸å
        cash_info = get_mock_cash_info()
        trade_amount = abs(target_weight - current_weight) * cash_info["total_market_value"]

        if trade_amount < min_trade_amount and target_weight != current_weight:
            risk_rejects.append(
                {
                    "symbol": symbol,
                    "rule": "min_trade_amount",
                    "trade_amount": trade_amount,
                    "limit": min_trade_amount,
                    "reason": f"交易金额{trade_amount:.0f}元低于最低限制{min_trade_amount}元",
                }
            )
            # å¦æäº¤æéé¢å¤ªå°ï¼äæå½åæé?            plan_df.at[idx, "target_weight"] = current_weight
            plan_df.at[idx, "action"] = "hold"
            plan_df.at[idx, "rationale"] += " [é£æ§è°æ´: äº¤æéé¢èå°ï¼äæç°ç¶]"

    return plan_df, risk_rejects


def apply_cash_limits(
    plan_df: pd.DataFrame, cash_info: dict[str, float]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    "åºç¨ç°ééå¶"
    risk_rejects: list[dict[str, Any]] = []

    # è®ç®éè¦çæ»ç°é?    buy_positions = plan_df[plan_df["action"] == "buy"]
    total_buy_weight = buy_positions["target_weight"].sum()
    total_portfolio_value = cash_info["total_cash"] + cash_info["total_market_value"]
    required_cash = total_buy_weight * total_portfolio_value

    # æ£æ¥ç°éåè¶³æ?    available_cash = cash_info["available_cash"]
    if required_cash > available_cash:
        # ææ¯ä¾ç¼©åä¹°å¥è®¢å?        scale_factor = available_cash / required_cash * 0.95  # ç?%ç¼å²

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
                        "reason": f"ç°éä¸è¶³ï¼æ{scale_factor:.2%}æ¯ä¾ç¼©åä¹°å¥",
                    }
                )

                plan_df.at[idx, "target_weight"] = scaled_weight
                plan_df.at[idx, "rationale"] += f" [é£æ§è°æ´: ç°ééå¶ï¼ç¼©åè³{scaled_weight:.2%}]"

    return plan_df, risk_rejects


def apply_risk_concentration_limits(
    plan_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    "åºç¨é£é©éä¸­åº¦éå?"
    risk_rejects: list[dict[str, Any]] = []

    # æ»æä»éå¶ï¼ä¸è¶è?5%ï¼?    max_total_position = 0.95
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
                    "reason": f"æ»æä»{total_weight:.2%}è¶éï¼æ{scale_factor:.2%}ç¼©å",
                }
            )

            plan_df.at[idx, "target_weight"] = scaled_weight
            plan_df.at[idx, "rationale"] += f" [é£æ§è°æ´: æ»ä»ä½éå¶ï¼ç¼©åè³{scaled_weight:.2%}]"

    # æ´»è·èç¥¨æ°ééå¶ï¼ä¸è¶è50åªï¼
    max_active_stocks = 50
    active_stocks = plan_df[plan_df["target_weight"] > 0.005]  # æéå¤§äº0.5%çè§ä¸ºæ´»è·?
    if len(active_stocks) > max_active_stocks:
        # ææéæåºï¼äçå?0å?        top_stocks = active_stocks.nlargest(max_active_stocks, "target_weight")

        for idx, row in plan_df.iterrows():
            if row["target_weight"] > 0.005 and idx not in top_stocks.index:
                risk_rejects.append(
                    {
                        "symbol": row["symbol"],
                        "rule": "max_active_stocks",
                        "original_weight": row["target_weight"],
                        "reason": f"活跃股票数超过{max_active_stocks}只限制，被移除",
                    }
                )

                plan_df.at[idx, "target_weight"] = 0.0
                plan_df.at[idx, "action"] = "hold"
                plan_df.at[idx, "rationale"] += " [é£æ§è°æ´: æ´»è·èç¥¨æ°ééå¶]"

    return plan_df, risk_rejects


def generate_risk_stats(
    plan_df: pd.DataFrame, risk_rejects: list[dict[str, Any]]
) -> dict[str, Any]:
    "çæé£æ§ç»è®æ¥å"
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

    # ç»è®åç±»é£æ§è§åçè§¦åæ¬æ?    rejection_stats = stats["risk_rejections"]
    rule_stats = rejection_stats["by_rule"]

    for reject in risk_rejects:
        rule = reject["rule"]
        if rule not in rule_stats:
            rule_stats[rule] = 0
        rule_stats[rule] += 1

    return stats


def main():
    # è·åææ°çtest_runç®å½
    test_run_dir = Path("/app/runs")
    latest_run = sorted(test_run_dir.glob("test_run_*"))[-1]

    c4_dir = latest_run / "C4_arbiter"
    c5_dir = latest_run / "C5_risk"
    c5_dir.mkdir(parents=True, exist_ok=True)

    print("开始C5风险检查任务")
    print("输入目录:", str(c4_dir))
    print("输出目录:", str(c5_dir))

    # 加载融合计划
    try:
        plan_df = load_fusion_plan(c4_dir)
    except FileNotFoundError as e:
        print(f"éè¯¯: {e}")
        return False

    # 获取当前持仓和现金信息    current_positions = get_mock_positions()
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

    # 写入风险调整后的计划
    plan_after_risk_file = c5_dir / "plan_after_risk.parquet"
    plan_df.to_parquet(plan_after_risk_file, index=False)
    print(f"\n风险调整计划写入: {plan_after_risk_file}")

    # 写入风险拒绝日志
    risk_reject_log_file = c5_dir / "risk_reject_log.json"
    with open(risk_reject_log_file, "w", encoding="utf-8") as f:
        json.dump(all_risk_rejects, f, ensure_ascii=False, indent=2)
    print(f"风险拒绝日志写入: {risk_reject_log_file}")

    # 生成风险统计数据
    risk_stats = generate_risk_stats(plan_df, all_risk_rejects)
    risk_stats_file = c5_dir / "risk_stats.json"
    with open(risk_stats_file, "w", encoding="utf-8") as f:
        json.dump(risk_stats, f, ensure_ascii=False, indent=2)
    print(f"风险统计数据写入: {risk_stats_file}")

    # 输出检查结果摘要
    print("\nC5风险检查完成")
    print("风险检查结果摘要:")
    print(f"- 总股票数: {risk_stats['total_symbols']}")
    print(f"- 活跃股票数: {risk_stats['active_symbols']}")
    print(f"- 风险后总权重: {risk_stats['total_weight_after_risk']:.1%}")
    print(f"- 买入订单: {risk_stats['action_distribution_after_risk']['buy']}")
    print(f"- 持有订单: {risk_stats['action_distribution_after_risk']['hold']}")
    print(f"- 卖出订单: {risk_stats['action_distribution_after_risk']['sell']}")
    print(f"- 风险拒绝次数: {risk_stats['risk_rejections']['total_rejections']}")

    rejection_stats = risk_stats["risk_rejections"]
    if rejection_stats["by_rule"]:
        print("- 风险规则触发统计:")
        for rule, count in rejection_stats["by_rule"].items():
            print(f"  * {rule}: {count} 次")

    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
