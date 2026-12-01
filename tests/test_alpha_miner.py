"""Tests for Alpha Miner discovery."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from analysis.alpha_miner import discover_alpha_miner
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    REQUIRED_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
)


class AlphaMinerTests(unittest.TestCase):
    def setUp(self) -> None:
        """Menyiapkan event log kecil untuk pengujian."""
        self.event_df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: [
                    "case-1",
                    "case-1",
                    "case-2",
                    "case-2",
                ],
                ACTIVITY_ATTRIBUTE: [
                    "Activity A",
                    "Activity B",
                    "Activity A",
                    "Activity C",
                ],
                TIMESTAMP_ATTRIBUTE: [
                    "2020-01-01T00:00:00Z",
                    "2020-01-01T01:00:00Z",
                    "2020-01-02T00:00:00Z",
                    "2020-01-02T01:00:00Z",
                ],
            }
        )

    @patch("analysis.alpha_miner.pm4py.discover_petri_net_alpha")
    def test_returns_alpha_miner_result(
        self,
        mock_discover: Mock,
    ) -> None:
        """Hasil discovery memiliki seluruh field yang dibutuhkan."""
        fake_net = object()
        fake_initial_marking = object()
        fake_final_marking = object()

        mock_discover.return_value = (
            fake_net,
            fake_initial_marking,
            fake_final_marking,
        )

        result = discover_alpha_miner(self.event_df)

        self.assertEqual(result["algorithm"], "Alpha Miner")
        self.assertIs(result["net"], fake_net)
        self.assertIs(
            result["initial_marking"],
            fake_initial_marking,
        )
        self.assertIs(
            result["final_marking"],
            fake_final_marking,
        )
        self.assertIsInstance(result["discovery_time"], float)
        self.assertGreaterEqual(result["discovery_time"], 0)
        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["event_count"], 4)

        mock_discover.assert_called_once()

        call_args = mock_discover.call_args
        self.assertEqual(
            call_args.kwargs["case_id_key"],
            CASE_ID_ATTRIBUTE,
        )
        self.assertEqual(
            call_args.kwargs["activity_key"],
            ACTIVITY_ATTRIBUTE,
        )
        self.assertEqual(
            call_args.kwargs["timestamp_key"],
            TIMESTAMP_ATTRIBUTE,
        )

    def test_missing_required_column_is_rejected(self) -> None:
        """DataFrame tanpa kolom wajib harus ditolak."""
        invalid_df = self.event_df.drop(
            columns=[ACTIVITY_ATTRIBUTE]
        )

        with self.assertRaisesRegex(
            ValueError,
            ACTIVITY_ATTRIBUTE,
        ):
            discover_alpha_miner(invalid_df)

    def test_empty_dataframe_is_rejected(self) -> None:
        """DataFrame kosong tidak dapat diproses."""
        empty_df = pd.DataFrame(columns=REQUIRED_ATTRIBUTES)

        with self.assertRaisesRegex(ValueError, "empty"):
            discover_alpha_miner(empty_df)

    def test_missing_case_id_is_rejected(self) -> None:
        """Case ID kosong harus ditolak."""
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, CASE_ID_ATTRIBUTE] = None

        with self.assertRaisesRegex(
            ValueError,
            CASE_ID_ATTRIBUTE,
        ):
            discover_alpha_miner(invalid_df)

    def test_missing_activity_is_rejected(self) -> None:
        """Activity kosong harus ditolak."""
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, ACTIVITY_ATTRIBUTE] = None

        with self.assertRaisesRegex(
            ValueError,
            ACTIVITY_ATTRIBUTE,
        ):
            discover_alpha_miner(invalid_df)

    def test_empty_activity_is_rejected(self) -> None:
        """Activity yang hanya berisi whitespace harus ditolak."""
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, ACTIVITY_ATTRIBUTE] = "   "

        with self.assertRaisesRegex(
            ValueError,
            ACTIVITY_ATTRIBUTE,
        ):
            discover_alpha_miner(invalid_df)

    def test_invalid_timestamp_is_rejected(self) -> None:
        """Timestamp yang tidak dapat dikonversi harus ditolak."""
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, TIMESTAMP_ATTRIBUTE] = "not-a-timestamp"

        with self.assertRaisesRegex(
            ValueError,
            "timestamp",
        ):
            discover_alpha_miner(invalid_df)

    def test_input_dataframe_is_not_modified(self) -> None:
        """Fungsi tidak mengubah DataFrame asli."""
        original_df = self.event_df.copy(deep=True)

        with patch(
            "analysis.alpha_miner.pm4py.discover_petri_net_alpha"
        ) as mock_discover:
            mock_discover.return_value = (
                object(),
                object(),
                object(),
            )

            discover_alpha_miner(self.event_df)

        pd.testing.assert_frame_equal(
            self.event_df,
            original_df,
        )

    def test_real_alpha_miner_discovery(self) -> None:
        """Alpha Miner PM4Py dapat menghasilkan Petri net."""
        result = discover_alpha_miner(self.event_df)

        self.assertIsNotNone(result["net"])
        self.assertIsNotNone(result["initial_marking"])
        self.assertIsNotNone(result["final_marking"])

        self.assertGreater(len(result["net"].places), 0)
        self.assertGreater(len(result["net"].transitions), 0)

        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["event_count"], 4)


if __name__ == "__main__":
    unittest.main()