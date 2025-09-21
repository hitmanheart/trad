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
                print(f"Loaded zoned evolution results from {self.zoned_results_path}")

        if self.trad_results_path:
            with open(self.trad_results_path, encoding="utf-8") as f:
                self.trad_data = json.load(f)
                print(f"Loaded traditional evolution results from {self.trad_results_path}")

    def analyze(self) -> str:
        """Analyze the loaded data and generate a markdown report."""
        if not self.zoned_data and not self.trad_data:
            return "No data to analyze."

        report = "# Evolution Analysis Report\n\n"
        if self.zoned_data:
            report += self.analyze_zoned_results()
        if self.trad_data:
            report += self.analyze_trad_results()
        return report

    def analyze_zoned_results(self) -> str:
        """Analyzes zoned evolution results and returns a markdown string."""
        report = "## Zoned Evolution Results\n\n"

        if not self.zoned_data:
            return report + "No zoned evolution data available.\n\n"

        # Convert to DataFrame
        df = pd.DataFrame(self.zoned_data)
        if df.empty:
            return report + "No zoned evolution data available.\n\n"

        report += f"Total records: {len(df)}\n\n"

        # Filter successful evolutions
        successful_evolutions = df[
            (df["status"] == "completed")
            & (df["performance_metrics"].apply(lambda x: x.get("sharpe_ratio", 0)) > 0)
        ]

        if successful_evolutions.empty:
            return report + "No successful evolutions found.\n\n"

        # Overall statistics
        avg_sharpe = (
            successful_evolutions["performance_metrics"].apply(lambda x: x["sharpe_ratio"]).mean()
        )
        avg_return = (
            successful_evolutions["performance_metrics"].apply(lambda x: x["total_return"]).mean()
        )

        report += "### Overall Performance\n"
        report += f"- **Average Sharpe Ratio**: {avg_sharpe:.3f}\n"
        report += f"- **Average Total Return**: {avg_return:.2%}\n\n"

        report += "### Performance by Environment\n"
        env_perf = (
            successful_evolutions.groupby("environment")
            .agg(
                {
                    "performance_metrics.sharpe_ratio": "mean",
                    "performance_metrics.total_return": "mean",
                    "strategy_id": "count",
                }
            )
            .rename(columns={"strategy_id": "count"})
            .sort_values(by="performance_metrics.sharpe_ratio", ascending=False)
        )
        report += env_perf.to_markdown()
        report += "\n\n"

        # Best strategy
        best_strategy = successful_evolutions.loc[
            successful_evolutions["performance_metrics"].apply(lambda x: x["sharpe_ratio"]).idxmax()
        ]

        report += "### Best Strategy\n"
        report += f"- **Strategy ID**: {best_strategy['strategy_id']}\n"
        report += (
            f"- **Sharpe Ratio**: " f"{best_strategy['performance_metrics']['sharpe_ratio']:.3f}\n"
        )
        report += (
            f"- **Total Return**: " f"{best_strategy['performance_metrics']['total_return']:.2%}\n"
        )
        report += (
            f"- **Max Drawdown**: "
            f"{best_strategy['performance_metrics']['max_drawdown']:.2%}\n\n"
        )

        return report

    def analyze_trad_results(self) -> str:
        """Analyzes traditional evolution results and returns a markdown string."""
        report = "## Traditional Evolution Results\n\n"

        if not self.trad_data:
            return report + "No traditional evolution data available.\n\n"

        # Flatten the data structure
        all_strategies = []
        for trader_type, strategies in self.trad_data.items():
            for strategy in strategies:
                strategy["trader_type"] = trader_type
                all_strategies.append(strategy)

        if not all_strategies:
            return report + "No traditional evolution data available.\n\n"

        df = pd.DataFrame(all_strategies)

        # Best strategy per trader type
        report += "### Best Strategy by Trader Type\n"
        for trader_type in self.trad_data:
            trader_df = df[df["trader_type"] == trader_type].sort_values(
                by="sharpe_ratio", ascending=False
            )
            if not trader_df.empty:
                best_strategy = trader_df.iloc[0]
                report += f"- **Trader Type**: {best_strategy['trader_type'].upper()}\n"
                report += f"- **Strategy ID**: {best_strategy['strategy_id']}\n"
                report += f"- **Sharpe Ratio**: {best_strategy['sharpe_ratio']:.3f}\n"
                report += f"- **Total Return**: {best_strategy['total_return']:.2%}\n"
                report += f"- **Max Drawdown**: {best_strategy['max_drawdown']:.2%}\n\n"
            else:
                report += f"- **Trader Type**: {trader_type.upper()}\n"
                report += "No successful strategies found.\n\n"

        # Overall best strategy
        overall_best = df.loc[df["sharpe_ratio"].idxmax()]

        report += "### Overall Best Strategy\n"
        report += f"- **Trader Type**: {overall_best['trader_type'].upper()}\n"
        report += f"- **Strategy ID**: {overall_best['strategy_id']}\n"
        report += f"- **Sharpe Ratio**: {overall_best['sharpe_ratio']:.3f}\n"
        report += f"- **Total Return**: {overall_best['total_return']:.2%}\n"

        return report


if __name__ == "__main__":
    output_dir = Path("./results")
    analyzer = ResultAnalyzer(output_dir)
    analyzer.load_data()
    report_content = analyzer.analyze()
    report_path = output_dir / "analysis_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_content)

    print(f"\nAnalysis report saved to {report_path}")
    print("\n--- Analysis Report ---")
    print(report_content)
