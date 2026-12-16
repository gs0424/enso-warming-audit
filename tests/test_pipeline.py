from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = REPOSITORY_ROOT / "skills" / "enso-warming-audit" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import run_pipeline as pipeline  # noqa: E402


class ParserAndAlignmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temperature = pipeline.parse_gistemp(REPOSITORY_ROOT / "data/raw/gistemp.csv")
        cls.oni = pipeline.parse_oni(REPOSITORY_ROOT / "data/raw/oni.txt")
        cls.records = pipeline.build_monthly_records(
            cls.temperature, cls.oni, start_year=1980, end_year=2025, max_lag=12
        )

    def test_reference_grid_is_complete_and_unique(self) -> None:
        keys = {(r["year"], r["month"]) for r in self.records}
        self.assertEqual(len(self.records), 552)
        self.assertEqual(len(keys), 552)
        self.assertTrue(all(math.isfinite(r["temperature"]) for r in self.records))
        self.assertTrue(
            all(all(value is not None for value in r["oni_lags"]) for r in self.records)
        )

    def test_season_labels_map_to_center_months(self) -> None:
        # DJF 2024 is centered on January 2024; NDJ 2024 is centered on December 2024.
        rows = {}
        for line in (REPOSITORY_ROOT / "data/raw/oni.txt").read_text(encoding="utf-8-sig").splitlines():
            bits = line.split()
            if len(bits) == 4 and bits[0] in {"DJF", "JFM", "NDJ"} and bits[1] == "2024":
                rows[bits[0]] = float(bits[3])
        self.assertEqual(self.oni[(2024, 1)], rows["DJF"])
        self.assertEqual(self.oni[(2024, 2)], rows["JFM"])
        self.assertEqual(self.oni[(2024, 12)], rows["NDJ"])

    def test_lag_direction_uses_past_oni(self) -> None:
        row = next(r for r in self.records if r["year"] == 2024 and r["month"] == 4)
        oni_jan_2024 = self.oni[(2024, 1)]
        self.assertEqual(row["oni_lags"][3], oni_jan_2024)

    def test_full_window_lag_scan_peaks_at_three_months(self) -> None:
        scan = pipeline.lag_scan(self.records, max_lag=12)
        best = max(scan, key=lambda row: row["correlation"])
        self.assertEqual(best["lag_months"], 3)
        self.assertGreater(best["correlation"], 0.19)


class RegressionTests(unittest.TestCase):
    def test_ols_point_recovers_noiseless_coefficients(self) -> None:
        x = np.linspace(-2.0, 2.0, 25)
        X = np.column_stack([np.ones(len(x)), x])
        y = 4.0 + 2.5 * x
        beta = pipeline.ols_point(y, X)
        np.testing.assert_allclose(beta, [4.0, 2.5], atol=1e-12)

    def test_hac_covariance_is_positive_for_noisy_linear_data(self) -> None:
        rng = np.random.default_rng(7)
        x = np.linspace(-2.0, 2.0, 120)
        noise = rng.normal(0.0, 0.1, len(x))
        X = np.column_stack([np.ones(len(x)), x])
        y = 4.0 + 2.5 * x + noise
        fit = pipeline.ols_hac(y, X, bandwidth=6)
        self.assertAlmostEqual(float(fit["beta"][1]), 2.5, delta=0.03)
        self.assertTrue(np.all(np.diag(fit["covariance"]) > 0))
        low, high = pipeline.ci95(float(fit["beta"][1]), float(fit["standard_errors"][1]))
        self.assertLess(low, 2.5)
        self.assertGreater(high, 2.5)


class EndToEndWorkflowTests(unittest.TestCase):
    def test_pipeline_passes_gates_and_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            arguments = [
                "--input-dir",
                str(REPOSITORY_ROOT / "data/raw"),
                "--results-dir",
                str(root / "results"),
                "--processed-dir",
                str(root / "processed"),
                "--site-data-dir",
                str(root / "site-data"),
            ]
            self.assertEqual(pipeline.main(arguments), 0)
            summary_first = json.loads((root / "results/summary.json").read_text(encoding="utf-8"))
            self.assertEqual(pipeline.main(arguments), 0)
            summary_second = json.loads((root / "results/summary.json").read_text(encoding="utf-8"))

            self.assertEqual(summary_first["main_model"], summary_second["main_model"])
            main_model = summary_first["main_model"]
            self.assertEqual(summary_first["window"]["n_months"], 552)
            self.assertEqual(main_model["lag_months"], 3)
            self.assertGreater(main_model["adjusted_slope_c_per_decade"], 0.18)
            self.assertLess(main_model["adjusted_slope_c_per_decade"], 0.24)
            self.assertGreater(main_model["delta_r2"], 0.02)
            self.assertEqual(main_model["hac_bandwidth"], 12)
            self.assertGreater(main_model["adjusted_slope_ci_low"], 0.0)
            self.assertGreater(main_model["enso_ci_low"], 0.0)

            validation = (root / "results/validation.log").read_text(encoding="utf-8")
            self.assertIn("OVERALL: PASS (9/9 gates)", validation)
            payload = json.loads((root / "site-data/analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(len(payload["monthly"]), 552)
            self.assertEqual(len(payload["scenario_grid"]), 28)
            self.assertEqual(len(payload["robustness"]), 14)


if __name__ == "__main__":
    unittest.main()
