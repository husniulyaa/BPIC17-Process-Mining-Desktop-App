"""Tests for Inductive Miner discovery."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from analysis.inductive_miner import (
    DEFAULT_NOISE_THRESHOLD,
    discover_inductive_miner,
)
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    REQUIRED_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
)

PATCH_TARGET = "analysis.inductive_miner.pm4py.discover_petri_net_inductive"


class InductiveMinerTests(unittest.TestCase):
    def setUp(self) -> None:
        """Menyiapkan event log kecil untuk pengujian."""
        self.event_df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["case-1", "case-1", "case-2", "case-2"],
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

    @patch(PATCH_TARGET)
    def test_returns_inductive_miner_result(self, mock_discover: Mock) -> None:
        """Hasil discovery memiliki seluruh field yang dibutuhkan."""
        fake_net = object()
        fake_initial_marking = object()
        fake_final_marking = object()
        mock_discover.return_value = (
            fake_net,
            fake_initial_marking,
            fake_final_marking,
        )

        result = discover_inductive_miner(self.event_df)

        self.assertEqual(result["algorithm"], "Inductive Miner")
        self.assertIs(result["net"], fake_net)
        self.assertIs(result["initial_marking"], fake_initial_marking)
        self.assertIs(result["final_marking"], fake_final_marking)
        self.assertIsInstance(result["discovery_time"], float)
        self.assertGreaterEqual(result["discovery_time"], 0)
        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["event_count"], 4)
        self.assertEqual(result["parameters"], {"noise_threshold": 0.0})
        self.assertIsInstance(result["pm4py_version"], str)
        mock_discover.assert_called_once()

    @patch(PATCH_TARGET)
    def test_baseline_uses_noise_threshold_zero_and_standard_keys(
        self,
        mock_discover: Mock,
    ) -> None:
        """Baseline tugas: noise_threshold=0.0 dan atribut kunci standar."""
        mock_discover.return_value = (object(), object(), object())

        discover_inductive_miner(self.event_df)

        self.assertEqual(DEFAULT_NOISE_THRESHOLD, 0.0)
        kwargs = mock_discover.call_args.kwargs
        self.assertEqual(kwargs["noise_threshold"], 0.0)
        self.assertEqual(kwargs["case_id_key"], CASE_ID_ATTRIBUTE)
        self.assertEqual(kwargs["activity_key"], ACTIVITY_ATTRIBUTE)
        self.assertEqual(kwargs["timestamp_key"], TIMESTAMP_ATTRIBUTE)
        self.assertIs(kwargs["multi_processing"], False)

    @patch(PATCH_TARGET)
    def test_custom_noise_threshold_is_forwarded_and_reported(
        self,
        mock_discover: Mock,
    ) -> None:
        mock_discover.return_value = (object(), object(), object())

        result = discover_inductive_miner(self.event_df, noise_threshold=0.2)

        self.assertEqual(mock_discover.call_args.kwargs["noise_threshold"], 0.2)
        self.assertEqual(result["parameters"], {"noise_threshold": 0.2})

    @patch(PATCH_TARGET)
    def test_invalid_noise_threshold_is_rejected_before_discovery(
        self,
        mock_discover: Mock,
    ) -> None:
        for bad_value in (-0.1, 1.5):
            with self.assertRaisesRegex(ValueError, "noise_threshold"):
                discover_inductive_miner(self.event_df, noise_threshold=bad_value)
        for bad_type in ("0.0", None, True):
            with self.assertRaises(TypeError):
                discover_inductive_miner(self.event_df, noise_threshold=bad_type)
        mock_discover.assert_not_called()

    @patch(PATCH_TARGET)
    def test_events_are_ordered_stably_by_case_and_timestamp(
        self,
        mock_discover: Mock,
    ) -> None:
        """Event log yang dikirim ke PM4Py terurut; timestamp sama ikut urutan asli."""
        captured: dict[str, pd.DataFrame] = {}

        def fake_discover(log, **kwargs):
            captured["log"] = log.copy()
            return object(), object(), object()

        mock_discover.side_effect = fake_discover

        shuffled = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["b", "a", "a", "a", "b"],
                ACTIVITY_ATTRIBUTE: ["B2", "A3", "A1", "A2", "B1"],
                TIMESTAMP_ATTRIBUTE: [
                    "2020-01-02T00:00:00Z",
                    "2020-01-02T00:00:00Z",  # sama dengan A1: A3 tampil lebih dulu
                    "2020-01-02T00:00:00Z",
                    "2020-01-03T00:00:00Z",
                    "2020-01-01T00:00:00Z",
                ],
            }
        )

        discover_inductive_miner(shuffled)

        self.assertEqual(
            captured["log"][ACTIVITY_ATTRIBUTE].tolist(),
            ["A3", "A1", "A2", "B1", "B2"],
        )

    @patch(PATCH_TARGET)
    def test_already_ordered_log_keeps_its_order(self, mock_discover: Mock) -> None:
        """Log hasil load_xes (sudah terurut) tidak berubah urutannya."""
        captured: dict[str, pd.DataFrame] = {}

        def fake_discover(log, **kwargs):
            captured["log"] = log.copy()
            return object(), object(), object()

        mock_discover.side_effect = fake_discover

        discover_inductive_miner(self.event_df)

        self.assertEqual(
            captured["log"][ACTIVITY_ATTRIBUTE].tolist(),
            self.event_df[ACTIVITY_ATTRIBUTE].tolist(),
        )

    def test_missing_required_column_is_rejected(self) -> None:
        invalid_df = self.event_df.drop(columns=[ACTIVITY_ATTRIBUTE])
        with self.assertRaisesRegex(ValueError, ACTIVITY_ATTRIBUTE):
            discover_inductive_miner(invalid_df)

    def test_empty_dataframe_is_rejected(self) -> None:
        empty_df = pd.DataFrame(columns=REQUIRED_ATTRIBUTES)
        with self.assertRaisesRegex(ValueError, "empty"):
            discover_inductive_miner(empty_df)

    def test_non_dataframe_is_rejected(self) -> None:
        with self.assertRaises(TypeError):
            discover_inductive_miner([("case-1", "A", "2020-01-01")])

    def test_missing_case_id_is_rejected(self) -> None:
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, CASE_ID_ATTRIBUTE] = None
        with self.assertRaisesRegex(ValueError, CASE_ID_ATTRIBUTE):
            discover_inductive_miner(invalid_df)

    def test_missing_activity_is_rejected(self) -> None:
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, ACTIVITY_ATTRIBUTE] = None
        with self.assertRaisesRegex(ValueError, ACTIVITY_ATTRIBUTE):
            discover_inductive_miner(invalid_df)

    def test_blank_activity_is_rejected(self) -> None:
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, ACTIVITY_ATTRIBUTE] = "   "
        with self.assertRaisesRegex(ValueError, ACTIVITY_ATTRIBUTE):
            discover_inductive_miner(invalid_df)

    def test_invalid_timestamp_is_rejected(self) -> None:
        invalid_df = self.event_df.copy()
        invalid_df.loc[0, TIMESTAMP_ATTRIBUTE] = "not-a-timestamp"
        with self.assertRaisesRegex(ValueError, "timestamp"):
            discover_inductive_miner(invalid_df)

    @patch(PATCH_TARGET)
    def test_pm4py_failure_is_not_hidden(self, mock_discover: Mock) -> None:
        """Kegagalan PM4Py diteruskan, bukan diganti hasil lama atau model kosong."""
        mock_discover.side_effect = RuntimeError("discovery gagal")
        with self.assertRaisesRegex(RuntimeError, "discovery gagal"):
            discover_inductive_miner(self.event_df)

    @patch(PATCH_TARGET)
    def test_input_dataframe_is_not_modified(self, mock_discover: Mock) -> None:
        original_df = self.event_df.copy(deep=True)
        mock_discover.return_value = (object(), object(), object())

        discover_inductive_miner(self.event_df)

        pd.testing.assert_frame_equal(self.event_df, original_df)

    def test_real_inductive_miner_discovery(self) -> None:
        """Inductive Miner PM4Py benar-benar menghasilkan Petri net dan marking."""
        result = discover_inductive_miner(self.event_df)

        net = result["net"]
        self.assertGreater(len(net.places), 0)
        self.assertGreater(len(net.transitions), 0)
        self.assertGreater(len(net.arcs), 0)

        visible_labels = {t.label for t in net.transitions if t.label is not None}
        self.assertEqual(
            visible_labels,
            {"Activity A", "Activity B", "Activity C"},
        )
        self.assertEqual(sum(result["initial_marking"].values()), 1)
        self.assertEqual(sum(result["final_marking"].values()), 1)
        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["event_count"], 4)
        self.assertEqual(result["parameters"], {"noise_threshold": 0.0})


if __name__ == "__main__":
    unittest.main()
