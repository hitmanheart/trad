import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import TypedDict

import pandas as pd
import tushare as ts

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from zinfra.config.secret_provider import get_secret_provider

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)
TUSHARE_EXPLORER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

class ExplorationResult(TypedDict):
    available_fields: list[str]
    official_fields: list[str]
    total_official_fields: int
    error: str | None


class TushareExplorer:
    """Tushare API Explorer for automatically discovering and exploring API usage.

    This class is designed to help users understand the usage of the Tushare API,
    especially for free users. It can automatically discover available API
    interfaces, explore the data fields returned by each interface, and compare
    them with the official documentation to calculate the availability of each
    interface.

    Main features:
    - Automatically discover all available API interfaces.
    - Explore the data fields returned by each API interface.
    - Compare with the official documentation to calculate the availability of each interface.
    - Generate detailed exploration reports in Markdown format.
    - Support for custom API lists for focused exploration.

    Usage:
        # Initialize the explorer
        explorer = TushareExplorer(token='YOUR_TUSHARE_TOKEN', output_dir='./explore_results')

        # Run the exploration
        explorer.explore_apis()

        # Get exploration results
        results = explorer.get_exploration_results()
    """

    def __init__(
        self,
        token: str,
        output_dir: str | os.PathLike[str],
        custom_apis: list[str] | None = None,
        discovery_mode: bool = True,
        official_fields_path: str | os.PathLike[str] | None = None,
    ) -> None:
        """Initializes the Tushare explorer
        Args:
            token (str): Tushare API token
            output_dir (str): Output directory for saving exploration results
            custom_apis (list, optional): Custom list of API interfaces, if
            provided, this list will be used for
            exploration.
            discovery_mode (bool): Whether to enable automatic discovery mode
            to automatically discover all available API
            interfaces.
            official_fields_path (str, optional): Path to the official field
            table CSV file.
        """
        self.token = token
        self.output_dir = output_dir
        self.pro = None
        self.discovery_mode = discovery_mode
        self.common_free_apis = self._initialize_api_list()

        if custom_apis:
            self.custom_apis = custom_apis
        else:
            self.custom_apis = []

        self.all_apis: list[str] = []
        self.exploration_results: dict[str, ExplorationResult] = {}
        self.official_fields_df: pd.DataFrame | None

        # Load official field table
        if official_fields_path:
            self.official_fields_df = pd.read_csv(official_fields_path)
        else:
            self.official_fields_df = None

        # Create output directory
        os.makedirs(self.output_dir, exist_ok=True)

    def _initialize_api_list(self) -> list[str]:
        """Initializes the list of common free APIs"""
        return [
            "trade_cal",
            "namechange",
            "hs_const",
            "stock_company",
            "stock_basic",
            "new_share",
            "bak_basic",
        ]

    def _connect_tushare(self) -> None:
        """Connect to Tushare API"""
        if not self.pro:
            try:
                ts.set_token(self.token)
                self.pro = ts.pro_api()
                logger.info("Successfully connected to Tushare API.")
            except TUSHARE_EXPLORER_RECOVERABLE_EXCEPTIONS as e:
                logger.error("Failed to connect to Tushare API: %s", e)
                raise

    def discover_all_apis(self) -> None:
        """Automatically discover all available API interfaces"""
        if not self.discovery_mode:
            logger.info("Automatic discovery mode is disabled. Skipping API discovery.")
            return

        self._connect_tushare()
        if not self.pro:
            return

        logger.info("Starting to discover all available API interfaces...")
        try:
            # This is an indirect way to get all api list, may not be accurate
            # A more reliable way is to get it from the official documentation
            api_list = [
                name
                for name in dir(self.pro)
                if not name.startswith("_") and callable(getattr(self.pro, name))
            ]
            self.all_apis = sorted(api_list)
            logger.info("Successfully discovered %s APIs.", len(self.all_apis))
        except TUSHARE_EXPLORER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to discover APIs: %s", e)

    def get_official_fields(self, api_name: str) -> list[str]:
        """Get the official field list of the specified API"""
        if self.official_fields_df is None:
            return []
        try:
            fields = self.official_fields_df[self.official_fields_df["api_name"] == api_name][
                "field"
            ].tolist()
            return fields
        except TUSHARE_EXPLORER_RECOVERABLE_EXCEPTIONS as e:
            logger.warning("Failed to get official fields for API '%s': %s", api_name, e)
            return []

    def explore_api(self, api_name: str, **kwargs: object) -> dict[str, object] | None:
        """Explore a single API interface"""
        self._connect_tushare()
        if not self.pro:
            return None

        logger.info("Exploring API: %s...", api_name)
        try:
            # Get the API function object
            api_func = getattr(self.pro, api_name)

            # Get default parameters
            params = self._get_default_params(api_name)
            params.update(kwargs)  # Update with user-provided parameters

            # Call the API
            df = api_func(**params)
            time.sleep(0.5)  # To avoid exceeding the frequency limit

            if df is None or df.empty:
                logger.warning("API '%s' returned empty result.", api_name)
                return {"fields": [], "error": "Empty result"}

            # Record exploration results
            fields = df.columns.tolist()
            logger.info("API '%s' returned %s fields: %s", api_name, len(fields), fields)
            return {"fields": fields, "error": None}

        except TUSHARE_EXPLORER_RECOVERABLE_EXCEPTIONS as e:
            error_message = str(e)
            logger.error("Error exploring API '%s': %s", api_name, error_message)

            # Check for permission errors
            if "permission" in error_message.lower():
                return {
                    "fields": [],
                    "error": "Permission denied. May require higher permission.",
                }
            return {"fields": [], "error": error_message}

    def _get_default_params(self, api_name: str) -> dict[str, str]:
        """Get default parameters for the specified API"""
        # For some APIs, default parameters are required to get results
        # Here are some common default parameters
        default_params = {
            "trade_cal": {"exchange": "SSE", "start_date": "20230101"},
            "daily": {"trade_date": "20230103"},
            "adj_factor": {"trade_date": "20230103"},
            "suspend_d": {"suspend_type": "D", "trade_date": "20230103"},
            "hs_const": {"hs_type": "SH"},
            "stock_basic": {"list_status": "L"},
            "bak_daily": {"trade_date": "20230103"},
            "pledge_stat": {"end_date": "20230103"},
            "repurchase": {"ann_date": "20230103"},
            "share_float": {"trade_date": "20230103"},
            "stk_holdernumber": {"enddate": "20230331"},
            "top10_holders": {"period": "20230331"},
            "top10_floatholders": {"period": "20230331"},
            "fund_basic": {"market": "E"},
            "fund_nav": {"nav_date": "20230103"},
            "fund_div": {"ann_date": "20230103"},
            "fund_portfolio": {"ann_date": "20230331"},
            "fund_daily": {"trade_date": "20230103"},
            "index_basic": {"market": "SSE"},
            "index_daily": {"trade_date": "20230103"},
            "index_weight": {"trade_date": "20230103"},
            "index_classify": {"level": "L1"},
            "daily_basic": {"trade_date": "20230103"},
            "ggt_top10": {"trade_date": "20230103"},
            "hsgt_money": {"trade_date": "20230103"},
            "margin": {"trade_date": "20230103"},
            "margin_detail": {"trade_date": "20230103"},
            "top_list": {"trade_date": "20230103"},
            "concept": {},
            "concept_detail": {"id": "TS0"},
            "fut_basic": {"exchange": "CFFEX"},
            "fut_daily": {"trade_date": "20230103"},
            "opt_basic": {"exchange": "SSE"},
            "opt_daily": {"trade_date": "20230103"},
        }
        return default_params.get(api_name, {})

    def explore_apis(self, use_discovered_apis: bool = True) -> None:
        """Explore all specified API interfaces and generate a report.

        Args:
            use_discovered_apis (bool): Whether to use the discovered API list.
                                        If False, only common free APIs and
                                        custom APIs will be explored.

        """
        self._connect_tushare()
        if not self.pro:
            return

        # Discover all APIs if enabled
        if self.discovery_mode:
            self.discover_all_apis()

        # Determine the list of APIs to explore
        apis_to_explore = []
        if self.common_free_apis:
            apis_to_explore += self.common_free_apis
        if self.custom_apis:
            apis_to_explore += self.custom_apis
        if use_discovered_apis and self.all_apis:
            apis_to_explore += self.all_apis

        # Deduplicate
        apis_to_explore = sorted(list(set(apis_to_explore)))

        log_msg = (
            f"Starting to explore {len(apis_to_explore)} API interfaces "
            f"(common free interfaces + custom interfaces"
        )
        if self.discovery_mode and use_discovered_apis and self.all_apis:
            log_msg += "+ discovered interfaces"
        log_msg += ")..."
        logger.info(log_msg)
        all_api_info: dict[str, ExplorationResult] = {}
        for api_name in apis_to_explore:
            result = self.explore_api(api_name)
            if result:
                official_fields = self.get_official_fields(api_name)
                available_fields = result["fields"]
                all_api_info[api_name] = {
                    "available_fields": available_fields,
                    "official_fields": official_fields,
                    "total_official_fields": len(official_fields),
                    "error": result["error"],
                }

        self.exploration_results = all_api_info
        logger.info("API exploration completed.")

        # Generate report
        self.generate_report()

    def get_exploration_results(self) -> dict[str, ExplorationResult]:
        """Get the exploration results"""
        return self.exploration_results

    def generate_report(self) -> None:
        """Generate exploration report"""
        if not self.exploration_results:
            logger.warning("No exploration results to generate report.")
            return

        report_path = os.path.join(
            self.output_dir,
            f"tushare_api_exploration_report_{datetime.now():%Y%m%d%H%M%S}.md",
        )
        logger.info("Generating exploration report: %s", report_path)

        report_content = []
        report_content.append("# Tushare API Exploration Report")
        report_content.append(f"**Generation Time:** {datetime.now():%Y-%m-%d %H:%M:%S}")
        report_content.append(f"**Total APIs Explored:** {len(self.exploration_results)}\n")

        # Summary table
        report_content.append("## Summary\n")
        report_content.append("| Category | Count |")
        report_content.append("| :--- | :--- |")
        report_content.append(f"| Total APIs Explored | {len(self.exploration_results)} |")

        fully_available_apis = 0
        partially_available_apis = 0
        unavailable_apis = 0
        permission_denied_apis = 0
        error_apis = 0

        for _, result in self.exploration_results.items():
            if result["error"]:
                if "Permission denied" in result["error"]:
                    permission_denied_apis += 1
                else:
                    error_apis += 1
            elif (
                result["total_official_fields"] > 0
                and len(result["available_fields"]) == result["total_official_fields"]
            ):
                fully_available_apis += 1
            elif len(result["available_fields"]) > 0:
                partially_available_apis += 1
            else:
                unavailable_apis += 1

        report_content.append(f"| Fully Available APIs | {fully_available_apis} |")
        report_content.append(f"| Partially Available APIs | {partially_available_apis} |")
        report_content.append(f"| Unavailable APIs | {unavailable_apis} |")
        report_content.append(f"| Permission Denied APIs | {permission_denied_apis} |")
        report_content.append(f"| APIs with Other Errors | {error_apis} |\n")

        # Detailed report
        report_content.append("## Detailed Report\n")

        sorted_apis = sorted(
            self.exploration_results.items(),
            key=lambda item: (
                len(item[1]["available_fields"]) / item[1]["total_official_fields"]
                if item[1]["total_official_fields"] > 0
                else 0
            ),
            reverse=True,
        )

        report_content.append(
            "| API Name | Total Official Fields | "
            "Available Fields | Availability | Error Message |",
        )
        report_content.append("| :--- | :--- | :--- | :--- | :--- |")

        for api_name, result in sorted_apis:
            if result["total_official_fields"] > 0:
                availability_rate = (
                    len(result["available_fields"]) / result["total_official_fields"] * 100
                )
            else:
                availability_rate = 0
            error_msg = result["error"] if result["error"] else ""
            report_content.append(
                f"| {api_name} | {result['total_official_fields']} | "
                f"{len(result['available_fields'])} | {availability_rate:.2f}% |"
                f" {error_msg} |",
            )

        report_content.append("\n")

        # Field details
        report_content.append("## Field Details\n")
        for api_name, result in sorted_apis:
            report_content.append(f"### {api_name}\n")
            if result["error"]:
                report_content.append(f"**Error:** {result['error']}\n")
                continue

            report_content.append(f"- **Total Official Fields:** {result['total_official_fields']}")
            report_content.append(f"- **Available Fields:** {len(result['available_fields'])}")

            if result["total_official_fields"] > 0:
                availability_rate = (
                    len(result["available_fields"]) / result["total_official_fields"] * 100
                )
                availability_str = f"- **Availability:** {availability_rate:.2f}%"
            else:
                availability_str = "- **Availability:** N/A"
            report_content.append(availability_str)

            if result["total_official_fields"] > 0:
                report_content.append("\n**Available Fields List:**")
                report_content.append(f"```\n{result['available_fields']}\n```\n")

                missing_fields = sorted(
                    list(set(result["official_fields"]) - set(result["available_fields"])),
                )
                if missing_fields:
                    report_content.append("**Missing Fields List:**")
                    report_content.append(f"```\n{missing_fields}\n```\n")
            else:
                report_content.append("\n**Available Fields List:**")
                report_content.append(f"```\n{result['available_fields']}\n```\n")

        with open(report_path, "w", encoding="utf-8") as f:
            f.write("\n".join(report_content))

        logger.info("Exploration report generated successfully.")


if __name__ == "__main__":
    # Example usage:
    # Make sure to set the TUSHARE_TOKEN environment variable
    # Or pass the token directly to the constructor
    tushare_token = get_secret_provider().get_optional("TUSHARE_TOKEN", default="")
    if not tushare_token:
        raise ValueError(
            "Tushare token not found. Please set the TUSHARE_TOKEN environment variable.",
        )

    output_directory = "./tushare_exploration_results"

    # Initialize and run the explorer
    explorer = TushareExplorer(token=tushare_token, output_dir=output_directory)
    explorer.explore_apis()
