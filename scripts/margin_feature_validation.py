"""margin 特征有效性验证实验

目标：验证融资融券数据是否对选股有预测价值。
方法：构造 margin 特征 → 计算未来收益 → 分析相关性 + 分组对比。
约束：不修改任何生产代码，独立脚本运行。

用法：python scripts/margin_feature_validation.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

# ── 配置 ──────────────────────────────────────────────
# 验证窗口：最近 3 个月的 margin 数据
VALIDATION_MONTHS = 3
# 未来收益计算周期
FORWARD_DAYS = [1, 5, 10, 20]
# 最少需要的交易日数据
MIN_MARGIN_DAYS = 20
# 数据路径
MARGIN_DIR = Path("trad_data/unified/raw/stock/margin/daily")
STOCK_DIR = Path("trad_data/unified/raw/stock/stock_daily/daily")
FUNDAMENTAL_DIR = Path("trad_data/unified/raw/stock/fundamental/daily")


def load_margin_snapshots(n_months: int = 3) -> pd.DataFrame:
    """加载最近 N 个月的 margin 日快照，合并为一个 DataFrame。"""
    if not MARGIN_DIR.exists():
        print(f"ERROR: margin 目录不存在: {MARGIN_DIR}")
        sys.exit(1)

    files = sorted(MARGIN_DIR.glob("*.csv"))
    if not files:
        print("ERROR: margin 目录为空")
        sys.exit(1)

    # 取最近 N 个月（约 N*22 个交易日）
    target_count = n_months * 22
    recent_files = files[-target_count:] if len(files) > target_count else files

    parts = []
    for f in recent_files:
        try:
            df = pd.read_csv(f)
            if not df.empty:
                parts.append(df)
        except Exception:
            continue

    if not parts:
        print("ERROR: 无法加载任何 margin 文件")
        sys.exit(1)

    merged = pd.concat(parts, ignore_index=True)
    print(f"加载 margin 数据: {len(recent_files)} 天, {len(merged)} 行")
    return merged


def load_stock_daily_snapshots(dates: list[str]) -> pd.DataFrame:
    """加载指定日期的 stock_daily 快照。"""
    parts = []
    for d in dates:
        f = STOCK_DIR / f"{d}_stock_daily.csv"
        if f.exists():
            try:
                df = pd.read_csv(f)
                if not df.empty:
                    parts.append(df)
            except Exception:
                continue
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def load_fundamental_snapshots(dates: list[str]) -> pd.DataFrame:
    """加载指定日期的 fundamental 快照（取流通市值）。"""
    parts = []
    for d in dates:
        f = FUNDAMENTAL_DIR / f"{d}_fundamental.csv"
        if f.exists():
            try:
                df = pd.read_csv(f)
                if not df.empty:
                    parts.append(df)
            except Exception:
                continue
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def build_margin_features(margin_df: pd.DataFrame) -> pd.DataFrame:
    """从 margin 数据构造候选特征。

    输入：合并后的 margin DataFrame（多天多股票）
    输出：每行 = (symbol, date, feature_1, feature_2, ...)
    """
    df = margin_df.copy()

    # 确保列存在
    required = ["symbol", "date"]
    for c in required:
        if c not in df.columns:
            print(f"ERROR: margin 数据缺少列 {c}, 现有列: {list(df.columns)}")
            sys.exit(1)

    df["date"] = df["date"].astype(str)
    df = df.sort_values(["symbol", "date"])

    # 数值列转换
    num_cols = ["margin_balance", "short_balance", "margin_buy",
                "short_sell", "total_balance", "short_volume"]
    for c in num_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    features = []
    for sym, grp in df.groupby("symbol"):
        grp = grp.sort_values("date").reset_index(drop=True)
        if len(grp) < MIN_MARGIN_DAYS:
            continue

        # 特征 1: 融资余额 5 日变化率
        if "margin_balance" in grp.columns:
            grp["rzye_chg_5d"] = grp["margin_balance"].pct_change(5)
            # 特征 2: 融资余额 20 日变化率
            grp["rzye_chg_20d"] = grp["margin_balance"].pct_change(20)

        # 特征 3: 融券余额占比 = short_balance / total_balance
        if "short_balance" in grp.columns and "total_balance" in grp.columns:
            grp["short_ratio"] = grp["short_balance"] / grp["total_balance"].replace(0, np.nan)

        # 特征 4: 融资买入额 5 日均值（标准化为相对值）
        if "margin_buy" in grp.columns and "margin_balance" in grp.columns:
            grp["buy_intensity_5d"] = (
                grp["margin_buy"].rolling(5).mean()
                / grp["margin_balance"].replace(0, np.nan)
            )

        features.append(grp)

    if not features:
        print("ERROR: 无法构造任何 margin 特征")
        sys.exit(1)

    result = pd.concat(features, ignore_index=True)
    feature_cols = ["rzye_chg_5d", "rzye_chg_20d", "short_ratio", "buy_intensity_5d"]
    existing_features = [c for c in feature_cols if c in result.columns]
    print(f"构造特征: {existing_features}, 覆盖 {result['symbol'].nunique()} 只股票")
    return result


def compute_forward_returns(
    margin_features: pd.DataFrame,
    stock_daily: pd.DataFrame,
) -> pd.DataFrame:
    """计算每个 (symbol, date) 的未来 N 日收益率。"""
    if stock_daily.empty:
        print("WARNING: stock_daily 为空，无法计算收益率")
        return margin_features

    # 构建 symbol+date -> close 的查找表
    sd = stock_daily.copy()
    # stock_daily 用 trade_date 列（格式 YYYY-MM-DD），margin 用 date 列（格式 YYYYMMDD）
    if "trade_date" in sd.columns:
        sd["date"] = sd["trade_date"].astype(str).str.replace("-", "")
    elif "date" in sd.columns:
        sd["date"] = sd["date"].astype(str).str.replace("-", "")
    if "symbol" not in sd.columns and "ts_code" in sd.columns:
        sd["symbol"] = sd["ts_code"]
    sd["close"] = pd.to_numeric(sd["close"], errors="coerce")
    sd = sd.dropna(subset=["close"])
    sd = sd.sort_values(["symbol", "date"])

    # 为每只股票构建日期索引的 close 序列
    close_map: dict[str, pd.Series] = {}
    for sym, grp in sd.groupby("symbol"):
        s = grp.set_index("date")["close"].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        close_map[str(sym)] = s

    # 计算 forward returns
    for horizon in FORWARD_DAYS:
        col = f"fwd_ret_{horizon}d"
        margin_features[col] = np.nan

        for idx, row in margin_features.iterrows():
            sym = str(row["symbol"])
            dt = str(row["date"])
            if sym not in close_map:
                continue
            cs = close_map[sym]
            if dt not in cs.index:
                continue
            pos = cs.index.get_loc(dt)
            fwd_pos = pos + horizon
            if fwd_pos >= len(cs):
                continue
            c0 = cs.iloc[pos]
            c1 = cs.iloc[fwd_pos]
            if c0 > 0:
                margin_features.at[idx, col] = (c1 / c0) - 1.0

    return margin_features


def analyze_results(df: pd.DataFrame) -> dict:
    """分析 margin 特征与未来收益的关系。"""
    feature_cols = ["rzye_chg_5d", "rzye_chg_20d", "short_ratio", "buy_intensity_5d"]
    existing_features = [c for c in feature_cols if c in df.columns]
    return_cols = [f"fwd_ret_{h}d" for h in FORWARD_DAYS if f"fwd_ret_{h}d" in df.columns]

    results = {}

    print("\n" + "=" * 70)
    print("MARGIN 特征有效性验证报告")
    print("=" * 70)

    # 1. 相关性分析
    print("\n## 1. 特征-收益相关性（Pearson）")
    print(f"{'特征':<20} | " + " | ".join(f"{rc:>12}" for rc in return_cols))
    print("-" * (22 + 15 * len(return_cols)))

    for feat in existing_features:
        corrs = []
        for rc in return_cols:
            valid = df[[feat, rc]].dropna()
            if len(valid) > 30:
                corr = valid[feat].corr(valid[rc])
                corrs.append(f"{corr:>12.4f}")
            else:
                corrs.append(f"{'N/A':>12}")
        print(f"{feat:<20} | " + " | ".join(corrs))
        results[f"corr_{feat}"] = corrs

    # 2. 分组收益对比（quintile analysis）
    print("\n## 2. 分组收益对比（按特征五分位）")
    for feat in existing_features:
        for rc in return_cols:
            valid = df[[feat, rc, "symbol", "date"]].dropna()
            if len(valid) < 100:
                continue

            valid["quintile"] = pd.qcut(valid[feat], 5, labels=False, duplicates="drop")
            if valid["quintile"].nunique() < 3:
                continue

            grp_mean = valid.groupby("quintile")[rc].mean()
            grp_count = valid.groupby("quintile")[rc].count()

            print(f"\n  {feat} → {rc}:")
            print(f"  {'分位':<8} | {'平均收益':>10} | {'样本数':>8}")
            print(f"  {'-'*8} | {'-'*10} | {'-'*8}")
            for q in sorted(grp_mean.index):
                label = ["最低", "较低", "中等", "较高", "最高"][int(q)] if int(q) < 5 else f"Q{int(q)}"
                print(f"  {label:<8} | {grp_mean[q]:>10.4f} | {grp_count[q]:>8}")

            # 多空收益差
            if 0 in grp_mean.index and (grp_mean.index.max()) in grp_mean.index:
                spread = grp_mean[grp_mean.index.max()] - grp_mean[0]
                print(f"  多空差(Q5-Q1): {spread:.4f}")
                results[f"spread_{feat}_{rc}"] = spread

    # 3. 覆盖率统计
    print("\n## 3. 数据覆盖率")
    total_rows = len(df)
    for feat in existing_features:
        valid = df[feat].notna().sum()
        print(f"  {feat}: {valid}/{total_rows} ({valid/total_rows*100:.1f}%)")

    # 4. 结论
    print("\n## 4. 结论")
    significant_features = []
    for feat in existing_features:
        for rc in return_cols:
            valid = df[[feat, rc]].dropna()
            if len(valid) > 30:
                corr = abs(valid[feat].corr(valid[rc]))
                if corr > 0.02:  # 金融数据中 >2% 相关性已有意义
                    significant_features.append((feat, rc, corr))

    if significant_features:
        print("  以下特征显示出与收益率的统计关联：")
        for feat, rc, corr in sorted(significant_features, key=lambda x: -x[2]):
            print(f"    {feat} → {rc}: |corr|={corr:.4f}")
        print("\n  建议：值得进一步在回测中验证，可考虑接入 MoE 特征。")
    else:
        print("  未发现有统计意义的特征-收益关联。")
        print("  建议：暂不接入 MoE，避免增加噪声特征。")

    return results


def main():
    print("=" * 70)
    print("Margin 特征有效性验证实验")
    print(f"验证窗口: 最近 {VALIDATION_MONTHS} 个月")
    print(f"收益周期: {FORWARD_DAYS} 天")
    print("=" * 70)

    # 1. 加载 margin 数据
    margin_raw = load_margin_snapshots(VALIDATION_MONTHS)

    # 2. 构造特征
    margin_features = build_margin_features(margin_raw)

    # 3. 获取需要的日期范围（margin 日期 + 未来 20 天的 buffer）
    all_dates = sorted(margin_features["date"].unique())
    print(f"margin 日期范围: {all_dates[0]} ~ {all_dates[-1]}")

    # 加载 stock_daily（需要更宽的日期范围来计算 forward return）
    # 从 margin 最早日期往后扩展 30 天
    stock_dates = sorted(set(all_dates))
    # 也需要 margin 最后日期之后的数据来计算 forward return
    last_date = all_dates[-1]
    # 扫描 stock_daily 目录获取所有可用日期
    if STOCK_DIR.exists():
        all_stock_files = sorted(STOCK_DIR.glob("*.csv"))
        all_stock_dates = [f.stem.split("_")[0] for f in all_stock_files]
        # 取 margin 范围 + 后续 30 个交易日
        last_idx = -1
        for i, d in enumerate(all_stock_dates):
            if d >= last_date:
                last_idx = i
                break
        if last_idx >= 0:
            end_idx = min(last_idx + max(FORWARD_DAYS) + 5, len(all_stock_dates))
            stock_dates = all_stock_dates[
                max(0, all_stock_dates.index(all_dates[0]) - 5) : end_idx
            ]

    print(f"加载 stock_daily: {len(stock_dates)} 天")
    stock_daily = load_stock_daily_snapshots(stock_dates)
    print(f"stock_daily: {len(stock_daily)} 行")

    # 4. 计算 forward returns
    print("计算 forward returns...")
    margin_features = compute_forward_returns(margin_features, stock_daily)

    # 5. 分析
    results = analyze_results(margin_features)

    # 保存中间结果
    out_path = Path("runtime_data/margin_validation_result.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    feature_cols = ["symbol", "date", "margin_balance", "short_balance",
                    "rzye_chg_5d", "rzye_chg_20d", "short_ratio", "buy_intensity_5d"]
    return_cols = [f"fwd_ret_{h}d" for h in FORWARD_DAYS]
    save_cols = [c for c in feature_cols + return_cols if c in margin_features.columns]
    margin_features[save_cols].to_csv(out_path, index=False)
    print(f"\n中间结果已保存: {out_path}")


if __name__ == "__main__":
    main()
