import tempfile
import unittest

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from data.alerting_manager import AlertingManager
from data.missing_value_handler import MissingValueHandler
from data.outlier_detector import OutlierDetector
from data.quality_report import DataQualityReport


class TestDataQuality(unittest.TestCase):
    def setUp(self):
        """Set up test data and instances."""
        self.test_data = pd.DataFrame(
            {
                "A": [1, 2, np.nan, 4, 5],
                "B": [10, 20, 30, 40, 50],
                "C": [100, 200, 300, 400, 10000],  # Contains an outlier
            }
        )

    def test_missing_value_handler_fill_forward(self):
        """Test MissingValueHandler with fill_forward strategy."""
        config = {"strategy": "fill_forward"}
        handler = MissingValueHandler(config)
        df, missing_info = handler.handle(self.test_data.copy())
        self.assertEqual(df["A"].isnull().sum(), 0)
        self.assertEqual(df.loc[2, "A"], 2)
        self.assertEqual(missing_info["A"], 1)

    def test_missing_value_handler_mean(self):
        """Test MissingValueHandler with mean strategy."""
        config = {"strategy": "mean"}
        handler = MissingValueHandler(config)
        df, missing_info = handler.handle(self.test_data.copy())
        self.assertEqual(df["A"].isnull().sum(), 0)
        self.assertAlmostEqual(df.loc[2, "A"], self.test_data["A"].mean())
        self.assertEqual(missing_info["A"], 1)

    def test_outlier_detector_z_score(self):
        """Test OutlierDetector with z_score method."""
        config = {"method": "z_score", "threshold": 1.7, "columns": ["C"]}
        detector = OutlierDetector(config)
        _df, outlier_info = detector.handle(self.test_data.copy())
        self.assertIn(4, outlier_info.get("C", []))

    def test_outlier_detector_iqr(self):
        """Test OutlierDetector with iqr method."""
        config = {"method": "iqr", "threshold": 1.5, "columns": ["C"]}
        detector = OutlierDetector(config)
        _df, outlier_info = detector.handle(self.test_data.copy())
        self.assertIn(4, outlier_info.get("C", []))

    def test_data_quality_report(self):
        """Test DataQualityReport generation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            report = DataQualityReport(
                "test_type", {"enabled": True, "path": tmpdir}
            )
            report.record_initial_state(self.test_data)
            report.record_duplicates(len(self.test_data), len(self.test_data) - 1)
            report.record_missing_values({"A": 1})
            report.record_outliers({"C": [4]})
            report.record_final_state(self.test_data.dropna())

            summary = report.get_summary()
            self.assertEqual(summary["initial_rows"], 5)
            self.assertEqual(summary["final_rows"], 4)
            self.assertEqual(summary["duplicates_removed"], 1)
            self.assertEqual(summary["total_missing_values"], 1)
            self.assertEqual(summary["total_outliers_detected"], 1)
            self.assertAlmostEqual(summary["total_missing_ratio"], 1 / (5 * 3))

    @patch("logging.Logger.warning")
    def test_alerting_manager(self, mock_warning):
        """Test AlertingManager for high missing value ratio."""
        alert_config = {"enabled": True, "thresholds": {"total_missing_ratio": 0.05}}
        manager = AlertingManager(alert_config)

        report = MagicMock()
        report.get_summary.return_value = {
            "total_missing_ratio": 0.10,  # 10% > 5% threshold
            "total_outlier_ratio": 0.01,
        }

        manager.check_alerts(report)
        mock_warning.assert_called_once()
        self.assertIn("数据质量告警: total_missing_ratio过高!", mock_warning.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
