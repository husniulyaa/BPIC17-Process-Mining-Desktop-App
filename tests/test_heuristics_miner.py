from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from analysis.heuristics_miner import discover_heuristics_miner
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
)

PATCH_TARGET = "analysis.heuristics_miner.pm4py.discover_petri_net_heuristics"


class HeuristicsMinerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.event_df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["c1", "c1", "c2", "c2"],
                ACTIVITY_ATTRIBUTE: ["A", "B", "A", "C"],
                TIMESTAMP_ATTRIBUTE: [
                    "2020-01-01T00:00:00Z",
                    "2020-01-01T01:00:00Z",
                    "2020-01-02T00:00:00Z",
                    "2020-01-02T01:00:00Z",
                ],
            }
        )

    @patch(PATCH_TARGET)
    def test_result_shape_and_default_parameters(self, mock_discover: Mock) -> None:
        net, im, fm = object(), object(), object()
        mock_discover.return_value = (net, im, fm)

        result = discover_heuristics_miner(self.event_df)

        self.assertEqual(result["algorithm"], "Heuristics Miner")
        self.assertIs(result["net"], net)
        self.assertIs(result["initial_marking"], im)
        self.assertIs(result["final_marking"], fm)
        self.assertGreaterEqual(result["discovery_time"], 0.0)
        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["event_count"], 4)
        self.assertEqual(
            result["parameters"],
            {"dependency_threshold": 0.5, "and_threshold": 0.65, "loop_two_threshold": 0.5},
        )
        kwargs = mock_discover.call_args.kwargs
        self.assertEqual(kwargs["case_id_key"], CASE_ID_ATTRIBUTE)
        self.assertEqual(kwargs["activity_key"], ACTIVITY_ATTRIBUTE)
        self.assertEqual(kwargs["timestamp_key"], TIMESTAMP_ATTRIBUTE)

    def test_invalid_threshold_rejected(self) -> None:
        with self.assertRaises(ValueError):
            discover_heuristics_miner(self.event_df, dependency_threshold=1.5)
        with self.assertRaises(TypeError):
            discover_heuristics_miner(self.event_df, and_threshold="0.5")  # type: ignore[arg-type]

    def test_requires_valid_event_dataframe(self) -> None:
        with self.assertRaises(ValueError):
            discover_heuristics_miner(self.event_df.drop(columns=[ACTIVITY_ATTRIBUTE]))


if __name__ == "__main__":
    unittest.main()
