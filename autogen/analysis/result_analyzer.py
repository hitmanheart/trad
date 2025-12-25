import json
from pathlib import Path

import pandas as pd


class ResultAnalyzer:
    def __init__(self, output_path: Path):
        self.output_path = Path(output_path)
        self.zoned_results_path = self.find_latest_file("zoned_evolution_results_*.json")
        self.trad_results_path = self.find_latest_file("traditional_evolution_results_*.json")
        self.zoned_data = None
        self.trad_data = None

    def find_latest_file(self, pattern: str) -> Path | None:
        """Find the latest file in the output directory matching the pattern."""
        try:
            files = list(self.output_path.glob(pattern))
            if not files:
                return None
            latest_file = max(files, key=lambda x: x.stat().st_mtime)
            return latest_file
        except ValueError:
            return None

    def load_data(self):
        """Load the JSON data from the result files."""
        if self.zoned_results_path:
            with open(self.zoned_results_path, encoding="utf-8") as f:
                self.zoned_data = json.load(f)
                print(f"✅ Loaded zoned evolution results from: {self.zoned_results_path}")
        else:
            print("⚠️ Zoned evolution results file not found.")

        if self.trad_results_path:
            with open(self.trad_results_path, encoding="utf-8") as f:
                self.trad_data = json.load(f)
                print(f"✅ Loaded traditional evolution results from: {self.trad_results_path}")
        else:
            print("⚠️ Traditional evolution results file not found.")

    def analyze(self) -> str:
        """Analyze the loaded data and generate a markdown report."""
        if not self.zoned_data and not self.trad_data:
            return "No data to analyze."

        report = "# 进化策略分析报告\n\n"
        if self.zoned_data:
            report += self.analyze_zoned_results()
        if self.trad_data:
            report += self.analyze_trad_results()
        return report

    def analyze_zoned_results(self) -> str:
        """Analyzes zoned evolution results and returns a markdown string."""
        report = "## 分区进化结果分析\n\n"
        if not self.zoned_data:
            return report + "没有找到分区进化结果。\n"

        # 转换为DataFrame进行分析
        df = pd.DataFrame(self.zoned_data)
        if df.empty:
            return report + "没有找到分区进化结果。\n"

        report += f"共进行了 **{len(df)}** 次分区进化实验。\n\n"

        # 总体性能
        report += "### 总体性能概览\n"
        successful_evolutions = df[df["performance_metrics.sharpe_ratio"].notna()]
        report += f"- **成功进化环境数**: {len(successful_evolutions)}\n"
        if not successful_evolutions.empty:
            avg_sharpe = successful_evolutions["performance_metrics.sharpe_ratio"].mean()
            avg_return = successful_evolutions["performance_metrics.total_return"].mean()
            report += f"- **平均夏普比率**: {avg_sharpe:.3f}\n"
            report += f"- **平均总回报率**: {avg_return:.2%}\n\n"

        # 按环境分析
        report += "### 各市场环境表现\n"
        env_perf = (
            successful_evolutions.groupby("environment")
            .agg(
                {
                    "performance_metrics.sharpe_ratio": "mean",
                    "performance_metrics.total_return": "mean",
                    "strategy_id": "count",
                },
            )
            .rename(columns={"strategy_id": "策略数量"})
            .sort_values(by="performance_metrics.sharpe_ratio", ascending=False)
        )
        report += env_perf.to_markdown()
        report += "\n\n"

        # 最佳策略
        report += "### 最佳环境策略\n"
        if not successful_evolutions.empty:
            best_strategy = successful_evolutions.loc[
                successful_evolutions["performance_metrics.sharpe_ratio"].idxmax()
            ]
            report += f"表现最佳的策略来自 **{best_strategy['environment']}** 环境，"
            report += f"策略ID: **{best_strategy['strategy_id']}**。\n"
            report += f"- **夏普比率**: {best_strategy['performance_metrics.sharpe_ratio']:.3f}\n"
            report += f"- **总回报率**: {best_strategy['performance_metrics.total_return']:.2%}\n"
            report += f"- **最大回撤**: {best_strategy['performance_metrics.max_drawdown']:.2%}\n\n"

        return report

    def analyze_trad_results(self) -> str:
        """Analyzes traditional evolution results and returns a markdown string."""
        report = "## 传统进化结果分析\n\n"
        if not self.trad_data:
            return report + "没有找到传统进化结果。\n"

        report += "### 各部落最佳策略表现\n"
        all_strategies = []
        for trader_type, strategies in self.trad_data.items():
            for s in strategies:
                eval_metrics = s["evaluation"]["general_performance"]
                eval_metrics["trader_type"] = trader_type
                eval_metrics["strategy_id"] = s["strategy"]["strategy_id"]
                all_strategies.append(eval_metrics)

        if not all_strategies:
            return report + "未找到任何有效策略。\n"

        df = pd.DataFrame(all_strategies)

        # 按部落展示最佳策略
        for trader_type in self.trad_data:
            trader_df = df[df["trader_type"] == trader_type].sort_values(
                by="sharpe_ratio",
                ascending=False,
            )
            if not trader_df.empty:
                best_strategy = trader_df.iloc[0]
                report += f"- **最佳策略ID**: {best_strategy['strategy_id']}\n"
                report += f"- **夏普比率**: {best_strategy['sharpe_ratio']:.3f}\n"
                report += f"- **总回报率**: {best_strategy['total_return']:.2%}\n"
                report += f"- **最大回撤**: {best_strategy['max_drawdown']:.2%}\n\n"
            else:
                report += "该部落没有生成有效策略。\n\n"

        # 综合最佳
        report += "### 综合最佳策略\n"
        if not df.empty:
            overall_best = df.loc[df["sharpe_ratio"].idxmax()]
            report += (
                "在所有部落中，综合表现最佳的策略来自 "
                f"**{overall_best['trader_type'].upper()}** 部落。\n"
            )
            report += f"- **策略ID**: {overall_best['strategy_id']}\n"
            report += f"- **夏普比率**: {overall_best['sharpe_ratio']:.3f}\n"
            report += f"- **总回报率**: {overall_best['total_return']:.2%}\n"

        return report


if __name__ == "__main__":
    output_dir = Path("./results")
    analyzer = ResultAnalyzer(output_dir)
    analyzer.load_data()
    report_content = analyzer.analyze()
    report_path = output_dir / "analysis_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_content)

    print(f"\n📊 分析报告已生成: {report_path}")
    print("\n--- 分析内容预览 ---")
    print(report_content)
