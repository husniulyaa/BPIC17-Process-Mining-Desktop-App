"""Tests for dataset overview calculations."""

from __future__ import annotations

import unittest

try:
    import pandas as pd
    from ui.pages.overview_page import (
        _compute_statistics_bundle,
        calculate_case_durations,
    )
except ImportError:
    pd = None
    calculate_case_durations = None
    _compute_statistics_bundle = None


@unittest.skipIf(
    pd is None,
    "Pandas and PySide6 are required for overview calculations.",
)
class OverviewCalculationTests(unittest.TestCase):
    def test_case_cycle_time_uses_full_case_timestamp_range(self) -> None:
        event_df = pd.DataFrame(
            {
                "case:concept:name": ["case-1", "case-2", "case-1", "case-2"],
                "concept:name": ["A", "A", "B", "B"],
                "time:timestamp": [
                    "2020-01-01T00:00:00Z",
                    "invalid",
                    "2020-01-01T02:30:00Z",
                    "2020-01-02T00:00:00Z",
                ],
            }
        )

        durations = calculate_case_durations(event_df).set_index("case:concept:name")

        self.assertEqual(
            durations.loc["case-1", "cycle_time"],
            pd.Timedelta(hours=2, minutes=30),
        )
        self.assertTrue(pd.isna(durations.loc["case-2", "cycle_time"]))
        self.assertEqual(len(durations), 2)

    def test_cycle_time_calculation_does_not_mutate_input(self) -> None:
        event_df = pd.DataFrame(
            {
                "case:concept:name": ["case-1", "case-1"],
                "concept:name": ["A", "B"],
                "time:timestamp": [
                    "2020-01-01T00:00:00Z",
                    "2020-01-01T01:00:00Z",
                ],
            }
        )
        original_columns = event_df.columns.tolist()

        calculate_case_durations(event_df)

        self.assertEqual(event_df.columns.tolist(), original_columns)

    def test_dataset_information_counts_active_dataframe_columns(self) -> None:
        event_df = pd.DataFrame(
            {
                "case:concept:name": ["case-1", "case-1", "case-2"],
                "concept:name": ["A", "B", "A"],
                "time:timestamp": [
                    "2020-01-01T00:00:00Z",
                    "2020-01-01T01:00:00Z",
                    "2020-01-02T00:00:00Z",
                ],
                "org:group": ["ward-1", "ward-1", "ward-2"],
            }
        )

        bundle = _compute_statistics_bundle(event_df)

        self.assertEqual(bundle["kpis"]["events"], "3")
        self.assertEqual(bundle["kpis"]["cases"], "2")
        self.assertEqual(bundle["kpis"]["activities"], "2")
        self.assertEqual(bundle["kpis"]["attributes"], "4")
        self.assertEqual(bundle["kpis"]["resources"], "N/A")

    def test_dataset_information_rejects_invalid_core_values(self) -> None:
        event_df = pd.DataFrame(
            {
                "case:concept:name": ["case-1"],
                "concept:name": ["A"],
                "time:timestamp": ["invalid"],
            }
        )

        with self.assertRaisesRegex(ValueError, "time:timestamp"):
            _compute_statistics_bundle(event_df)


if __name__ == "__main__":
    unittest.main()
