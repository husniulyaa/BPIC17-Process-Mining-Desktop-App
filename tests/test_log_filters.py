"""Tests untuk filter Time (A6) dan Top-K variant (A7)."""

from __future__ import annotations

import unittest

import pandas as pd

from analysis.log_filters import (
    TIME_MODE_EVENT_AFTER,
    TIME_MODE_START_IN_RANGE,
    has_tie_at_rank,
    match_event_attribute_positions,
    match_time_cases,
    match_top_k_variant_cases,
    variant_ranking,
)
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
    parse_event_timestamps,
)


def _work(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    """rows = (case, activity, timestamp ISO dengan offset asli)."""
    df = pd.DataFrame(rows, columns=["_cid", "_act", "_ts_raw"])
    df["_ts"] = parse_event_timestamps(df["_ts_raw"])
    return df.drop(columns="_ts_raw")


class TimeFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        # Offset +01:00 = waktu Belanda (BPIC2012) pada November.
        self.sub = _work(
            [
                ("oct_end", "A", "2011-10-31T23:30:00+01:00"),  # lokal 31 Okt
                ("oct_end", "B", "2011-11-02T10:00:00+01:00"),
                ("nov_start", "A", "2011-11-01T00:30:00+01:00"),  # 31 Okt 23:30 UTC
                ("nov_start", "B", "2011-11-05T10:00:00+01:00"),
                ("nov_mid", "A", "2011-11-15T12:00:00+01:00"),
                ("nov_mid", "B", "2011-11-30T23:59:00+01:00"),
                ("nov_end", "A", "2011-11-30T23:30:00+01:00"),
                ("nov_end", "B", "2011-12-01T00:10:00+01:00"),  # event Desember lokal
                ("dec_start", "A", "2011-12-01T00:15:00+01:00"),  # 30 Nov 23:15 UTC
                ("dec_start", "B", "2011-12-03T10:00:00+01:00"),
            ]
        )

    def test_start_in_november_uses_original_time_zone(self) -> None:
        cases = match_time_cases(
            self.sub,
            mode=TIME_MODE_START_IN_RANGE,
            start="2011-11-01",
            end="2011-11-30",
            tz="Europe/Amsterdam",
        )
        self.assertEqual(cases, {"nov_start", "nov_mid", "nov_end"})

    def test_utc_gives_different_boundary_cases(self) -> None:
        cases = match_time_cases(
            self.sub,
            mode=TIME_MODE_START_IN_RANGE,
            start="2011-11-01",
            end="2011-11-30",
            tz="UTC",
        )
        # nov_start dimulai 31 Okt UTC (keluar), dec_start 30 Nov UTC (masuk)
        self.assertEqual(cases, {"nov_mid", "nov_end", "dec_start"})

    def test_event_after_end_date(self) -> None:
        cases = match_time_cases(
            self.sub,
            mode=TIME_MODE_EVENT_AFTER,
            start="2011-11-01",
            end="2011-11-30",
            tz="Europe/Amsterdam",
        )
        self.assertEqual(cases, {"nov_end", "dec_start"} | set())

    def test_stacked_start_then_event_after(self) -> None:
        in_nov = match_time_cases(
            self.sub, mode="start_in", start="2011-11-01", end="2011-11-30",
            tz="Europe/Amsterdam",
        )
        sub = self.sub[self.sub["_cid"].isin(in_nov)]
        after = match_time_cases(
            sub, mode="event_after", start="2011-11-01", end="2011-11-30",
            tz="Europe/Amsterdam",
        )
        self.assertEqual(after, {"nov_end"})

    def test_event_after_ignores_start_date(self) -> None:
        cases = match_time_cases(
            self.sub,
            mode=TIME_MODE_EVENT_AFTER,
            start="2012-01-01",  # lebih besar dari end, tidak boleh error
            end="2011-11-30",
            tz="Europe/Amsterdam",
        )
        self.assertEqual(cases, {"nov_end", "dec_start"})

    def test_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            match_time_cases(self.sub, mode="bogus", start="2011-11-01", end="2011-11-30")
        with self.assertRaises(ValueError):
            match_time_cases(self.sub, mode="start_in", start="2011-12-01", end="2011-11-01")
        self.assertEqual(
            match_time_cases(
                self.sub.iloc[0:0], mode="start_in", start="2011-11-01", end="2011-11-30"
            ),
            set(),
        )


class TopKVariantTests(unittest.TestCase):
    def setUp(self) -> None:
        rows = []
        ts = "2020-01-01T00:00:00Z"

        def add(prefix: str, count: int, acts: list[str]) -> None:
            for i in range(count):
                for a in acts:
                    rows.append((f"{prefix}{i}", a, ts))

        add("ab", 3, ["a", "b"])
        add("ac", 2, ["a", "c"])
        add("ad", 1, ["a", "d"])
        self.sub = _work(rows)

    def test_ranking_sorted_by_frequency(self) -> None:
        ranking = variant_ranking(self.sub)
        self.assertEqual([c for _, c in ranking], [3, 2, 1])

    def test_top_k(self) -> None:
        self.assertEqual(len(match_top_k_variant_cases(self.sub, 1)), 3)
        self.assertEqual(len(match_top_k_variant_cases(self.sub, 2)), 5)
        self.assertEqual(len(match_top_k_variant_cases(self.sub, 10)), 6)

    def test_percentage_of_activity_in_result(self) -> None:
        kept = match_top_k_variant_cases(self.sub, 2)
        sub = self.sub[self.sub["_cid"].isin(kept)]
        with_c = sub.loc[sub["_act"] == "c", "_cid"].nunique()
        self.assertAlmostEqual(100 * with_c / len(kept), 40.0)

    def test_tie_detection(self) -> None:
        self.assertFalse(has_tie_at_rank(variant_ranking(self.sub), 2))
        ranking = [(("a",), 2), (("b",), 2), (("c",), 1)]
        self.assertTrue(has_tie_at_rank(ranking, 1))


class FilterRuleIntegrationTests(unittest.TestCase):
    """Integrasi dengan evaluate_filter_rules (dilewati jika PySide6 tidak ada)."""

    def test_event_attribute_handles_none_and_empty_values(self) -> None:
        df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["c1", "c1", "c2"],
                ACTIVITY_ATTRIBUTE: ["A", None, "   "],
                TIMESTAMP_ATTRIBUTE: [
                    "2011-11-01T10:00:00Z",
                    "2011-11-01T11:00:00Z",
                    "2011-11-02T10:00:00Z",
                ],
            }
        )
        matches = match_event_attribute_positions(
            df,
            [0, 1, 2],
            attribute=ACTIVITY_ATTRIBUTE,
            selected_values=["(empty)"],
        )
        self.assertEqual(matches, [False, True, True])

    def test_event_attribute_activity_prefix_keeps_matching_events_only(self) -> None:
        df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["c1", "c1", "c2", "c2"],
                ACTIVITY_ATTRIBUTE: ["A_SUBMITTED", "O_CREATED", "A_APPROVED", "O_CANCELLED"],
                TIMESTAMP_ATTRIBUTE: [
                    "2011-11-01T10:00:00Z",
                    "2011-11-01T11:00:00Z",
                    "2011-11-02T10:00:00Z",
                    "2011-11-02T11:00:00Z",
                ],
                "lifecycle:transition": ["COMPLETE", "COMPLETE", "COMPLETE", "START"],
                "case:AMOUNT_REQ": [15000, 15000, 18000, 18000],
            }
        )

        positions = [0, 1, 2, 3]
        matches = match_event_attribute_positions(
            df,
            positions,
            attribute=ACTIVITY_ATTRIBUTE,
            selected_values=["A_SUBMITTED", "A_APPROVED"],
        )
        self.assertEqual(matches, [True, False, True, False])

        try:
            from ui.pages.filters_page import FilterRule, evaluate_filter_rules
        except ImportError:
            self.skipTest("PySide6 tidak tersedia")

        rule = FilterRule(
            rule_id=1,
            kind="event_attribute",
            params={
                "attribute": ACTIVITY_ATTRIBUTE,
                "values": ["A_SUBMITTED", "A_APPROVED"],
            },
        )
        out, stats = evaluate_filter_rules(df, [rule])
        self.assertEqual(out[ACTIVITY_ATTRIBUTE].tolist(), ["A_SUBMITTED", "A_APPROVED"])
        self.assertEqual(stats["kept_cases"], 2)
        self.assertEqual(out["case:AMOUNT_REQ"].tolist(), [15000, 18000])
        self.assertEqual(out["lifecycle:transition"].tolist(), ["COMPLETE", "COMPLETE"])

    def test_event_attribute_lifecycle_complete_keeps_only_complete_events(self) -> None:
        df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["c1", "c1", "c2", "c2"],
                ACTIVITY_ATTRIBUTE: ["A_SUBMITTED", "A_APPROVED", "A_DECLINED", "A_CANCELLED"],
                TIMESTAMP_ATTRIBUTE: [
                    "2011-11-01T10:00:00Z",
                    "2011-11-01T11:00:00Z",
                    "2011-11-02T10:00:00Z",
                    "2011-11-02T11:00:00Z",
                ],
                "lifecycle:transition": ["COMPLETE", "START", "COMPLETE", "COMPLETE"],
            }
        )

        try:
            from ui.pages.filters_page import FilterRule, evaluate_filter_rules
        except ImportError:
            self.skipTest("PySide6 tidak tersedia")

        rule = FilterRule(
            rule_id=1,
            kind="event_attribute",
            params={
                "attribute": "lifecycle:transition",
                "values": ["COMPLETE"],
            },
        )
        out, stats = evaluate_filter_rules(df, [rule])
        self.assertTrue(
            out["lifecycle:transition"].eq("COMPLETE").all()
        )
        self.assertEqual(out[ACTIVITY_ATTRIBUTE].tolist(), ["A_SUBMITTED", "A_DECLINED", "A_CANCELLED"])
        self.assertEqual(stats["kept_cases"], 2)

    def test_rules_keep_all_events_of_matching_cases(self) -> None:
        try:
            from ui.pages.filters_page import FilterRule, evaluate_filter_rules
        except ImportError:
            self.skipTest("PySide6 tidak tersedia")
        df = pd.DataFrame(
            {
                CASE_ID_ATTRIBUTE: ["c1", "c1", "c2", "c2"],
                ACTIVITY_ATTRIBUTE: ["A", "B", "A", "B"],
                TIMESTAMP_ATTRIBUTE: [
                    "2011-11-10T10:00:00+01:00",
                    "2011-12-10T10:00:00+01:00",
                    "2011-10-10T10:00:00+02:00",
                    "2011-11-10T10:00:00+01:00",
                ],
            }
        )
        rule = FilterRule(
            rule_id=1,
            kind="time",
            params={
                "mode": "start_in",
                "start": "2011-11-01",
                "end": "2011-11-30",
                "tz": "Europe/Amsterdam",
            },
        )
        out, stats = evaluate_filter_rules(df, [rule])
        self.assertEqual(stats["kept_cases"], 1)
        self.assertEqual(len(out), 2)  # semua event c1 dipertahankan

        top = FilterRule(rule_id=2, kind="variation", params={"mode": "top_k", "top_k": 1})
        out, stats = evaluate_filter_rules(df, [top])
        self.assertEqual(stats["kept_cases"], 2)

    def test_last_step_percentage_is_relative_to_previous_filter(self) -> None:
        try:
            from ui.pages.filters_page import FilterRule, evaluate_filter_rules
        except ImportError:
            self.skipTest("PySide6 tidak tersedia")
        rows = []
        # 3 case [A,B], 2 case [A,C], 1 case [A,D]; A_DECLINED = "C"
        for prefix, count, acts in (("ab", 3, ["A", "B"]), ("ac", 2, ["A", "C"]), ("ad", 1, ["A", "D"])):
            for i in range(count):
                for j, a in enumerate(acts):
                    rows.append(
                        {
                            CASE_ID_ATTRIBUTE: f"{prefix}{i}",
                            ACTIVITY_ATTRIBUTE: a,
                            TIMESTAMP_ATTRIBUTE: f"2020-01-01T00:0{j}:00Z",
                        }
                    )
        df = pd.DataFrame(rows)
        top = FilterRule(rule_id=1, kind="variation", params={"mode": "top_k", "top_k": 2})
        has_c = FilterRule(
            rule_id=2,
            kind="rework",
            params={"activity": "C", "lifecycle": "(Any)", "min_count": 1},
        )
        _, stats = evaluate_filter_rules(df, [top, has_c])
        self.assertEqual(stats["step_counts"], [5, 2])
        self.assertEqual(stats["kept_cases"], 2)
        self.assertEqual(stats["last_step_prev"], 5)
        self.assertAlmostEqual(stats["last_step_pct"], 40.0)


if __name__ == "__main__":
    unittest.main()