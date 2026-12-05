"""Unit & GUI tests for Tahap 2 Petri Net layout, adapters, GUI page, and PNG/SVG export."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils

from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
)
from ui.tahap2_adapters import (
    ALGO_ALPHA,
    ALGO_INDUCTIVE,
    normalize_evaluation_result,
    prepare_discovery_dataframe,
    run_discovery_algorithm,
    run_model_evaluation,
)
from utils.petri_net_layout import compute_petri_net_layout

try:
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow
    from ui.pages.petri_net_page import PetriNetPage
except ImportError:
    QApplication = None
    QImage = None
    MainWindow = None
    PetriNetPage = None


def _sepsis_like_df() -> pd.DataFrame:
    """Synthetic Sepsis-like event log with loops, parallelism, and branching."""
    rows = [
        # Case S1: standard path with repeated lab checks (CRP loop) -> Release A
        ("S1", "ER Registration", "2026-02-01T08:00:00Z"),
        ("S1", "ER Triage", "2026-02-01T08:15:00Z"),
        ("S1", "ER Sepsis Triage", "2026-02-01T08:25:00Z"),
        ("S1", "CRP", "2026-02-01T09:00:00Z"),
        ("S1", "Leucocytes", "2026-02-01T09:05:00Z"),
        ("S1", "IV Liquid", "2026-02-01T09:30:00Z"),
        ("S1", "IV Antibiotics", "2026-02-01T09:40:00Z"),
        ("S1", "CRP", "2026-02-01T14:00:00Z"),
        ("S1", "Admission NC", "2026-02-01T15:00:00Z"),
        ("S1", "Release A", "2026-02-03T10:00:00Z"),
        # Case S2: swapped lab order (parallel) -> Release B
        ("S2", "ER Registration", "2026-02-02T10:00:00Z"),
        ("S2", "ER Triage", "2026-02-02T10:10:00Z"),
        ("S2", "ER Sepsis Triage", "2026-02-02T10:20:00Z"),
        ("S2", "Leucocytes", "2026-02-02T10:45:00Z"),
        ("S2", "CRP", "2026-02-02T10:50:00Z"),
        ("S2", "IV Antibiotics", "2026-02-02T11:10:00Z"),
        ("S2", "IV Liquid", "2026-02-02T11:20:00Z"),
        ("S2", "Admission NC", "2026-02-02T12:30:00Z"),
        ("S2", "Release B", "2026-02-04T09:00:00Z"),
        # Case S3: skips Admission NC -> Release A directly (induces silent tau in IM!)
        ("S3", "ER Registration", "2026-02-03T07:00:00Z"),
        ("S3", "ER Triage", "2026-02-03T07:10:00Z"),
        ("S3", "ER Sepsis Triage", "2026-02-03T07:15:00Z"),
        ("S3", "CRP", "2026-02-03T07:45:00Z"),
        ("S3", "Release A", "2026-02-03T11:00:00Z"),
    ]
    return pd.DataFrame(
        rows,
        columns=[CASE_ID_ATTRIBUTE, ACTIVITY_ATTRIBUTE, TIMESTAMP_ATTRIBUTE],
    )


class PetriNetLayoutTests(unittest.TestCase):
    def test_alpha_and_inductive_layouts_include_all_elements_and_orientations(self) -> None:
        df = _sepsis_like_df()
        alpha_res = run_discovery_algorithm(df, ALGO_ALPHA)
        im_res = run_discovery_algorithm(df, ALGO_INDUCTIVE, noise_threshold=0.0)

        for res, expect_silent in ((alpha_res, False), (im_res, True)):
            for orient in ("LR", "TB"):
                layout = compute_petri_net_layout(
                    res["net"],
                    res["initial_marking"],
                    res["final_marking"],
                    orientation=orient,
                )
                stats = layout["stats"]
                self.assertGreater(stats["place_count"], 0)
                self.assertGreater(stats["transition_count"], 0)
                self.assertGreater(stats["arc_count"], 0)
                self.assertEqual(stats["orientation"], orient)

                nodes = layout["nodes"]
                init_places = [n for n in nodes.values() if n["is_initial"]]
                fin_places = [n for n in nodes.values() if n["is_final"]]
                self.assertGreaterEqual(len(init_places), 1)
                self.assertGreaterEqual(len(fin_places), 1)

                if expect_silent:
                    self.assertGreater(stats["silent_transition_count"], 0)
                    self.assertTrue(any(n["is_silent"] for n in nodes.values()))

    def test_layout_handles_disconnected_components_and_empty_net(self) -> None:
        empty = compute_petri_net_layout(None)
        self.assertEqual(empty["nodes"], {})
        self.assertEqual(empty["edges"], [])

        # Synthetic net with an isolated place + transition island
        net = PetriNet("disconnected_test")
        p_start = PetriNet.Place("source")
        p_end = PetriNet.Place("sink")
        t_main = PetriNet.Transition("t1", "A")
        p_iso = PetriNet.Place("p_island")
        t_iso = PetriNet.Transition("t_tau", None)
        for p in (p_start, p_end, p_iso):
            net.places.add(p)
        for t in (t_main, t_iso):
            net.transitions.add(t)
        petri_utils.add_arc_from_to(p_start, t_main, net)
        petri_utils.add_arc_from_to(t_main, p_end, net)
        petri_utils.add_arc_from_to(p_iso, t_iso, net)

        im = Marking({p_start: 1})
        fm = Marking({p_end: 1})
        layout = compute_petri_net_layout(net, im, fm, orientation="LR")
        self.assertEqual(layout["stats"]["place_count"], 3)
        self.assertEqual(layout["stats"]["silent_transition_count"], 1)
        self.assertEqual(layout["stats"]["arc_count"], 3)
        # Disconnected island should not share exact (x, y) with main source
        coords = {(round(n["x"], 1), round(n["y"], 1)) for n in layout["nodes"].values()}
        self.assertEqual(len(coords), 5)


class Tahap2AdapterTests(unittest.TestCase):
    def test_alpha_uses_husni_module_and_preprocessing_is_deterministic(self) -> None:
        df = _sepsis_like_df()
        before = df.copy(deep=True)
        shuffled = df.sample(frac=1.0, random_state=7).reset_index(drop=True)

        c1, info1 = prepare_discovery_dataframe(df)
        c2, info2 = prepare_discovery_dataframe(shuffled)
        pd.testing.assert_frame_equal(df, before)
        pd.testing.assert_frame_equal(c1, c2)
        self.assertEqual(info1["case_count"], 3)
        self.assertEqual(info2["clean_events"], len(df))

        alpha_res = run_discovery_algorithm(df, ALGO_ALPHA)
        self.assertEqual(alpha_res["source_module"], "analysis.alpha_miner.discover_alpha_miner")
        self.assertGreaterEqual(alpha_res["discovery_time"], 0.0)

        im_res = run_discovery_algorithm(df, ALGO_INDUCTIVE, noise_threshold=0.0)
        self.assertEqual(im_res["algorithm"], "Inductive Miner")
        self.assertEqual(im_res["parameters"]["noise_threshold"], 0.0)
        self.assertEqual(
            im_res["source_module"],
            "analysis.inductive_miner.discover_inductive_miner",
        )

        ev_im = run_model_evaluation(
            im_res["clean_df"],
            im_res["net"],
            im_res["initial_marking"],
            im_res["final_marking"],
            algorithm_name="Inductive Miner",
            soundness_timeout=None,
        )
        self.assertEqual(
            ev_im["source_module"],
            "analysis.model_evaluation.evaluate_petri_net_model",
        )
        self.assertTrue(ev_im["is_sound"])
        self.assertEqual(ev_im["soundness_status"], "Sound")
        self.assertIsNotNone(ev_im["metrics"]["fitness"]["value"])
        self.assertAlmostEqual(ev_im["metrics"]["fitness"]["value"], 1.0, places=3)

    def test_normalize_evaluation_handles_na_and_reasons_cleanly(self) -> None:
        raw = {
            "algorithm": "Alpha Miner",
            "soundness": {
                "is_sound": False,
                "status": "Unsound",
                "reason": "Dead transition terdeteksi pada Alpha Miner.",
                "diagnostics": None,
            },
            "metrics": {
                "fitness": {"value": "N/A", "reason": "Model tidak sound."},
                "precision": {"value": "N/A", "reason": "Alignment gagal."},
                "generalization": {"value": 0.75, "reason": None},
                "simplicity": {"value": 0.50, "reason": None},
            },
            "warnings": ["[Alpha Miner] Unsound"],
        }
        norm = normalize_evaluation_result(raw)
        self.assertFalse(norm["is_sound"])
        self.assertEqual(norm["soundness_status"], "Unsound")
        self.assertIn("Dead transition", norm["soundness_reason"])
        self.assertEqual(norm["metrics"]["fitness"]["display"], "N/A")
        self.assertIn("tidak sound", norm["metrics"]["fitness"]["reason"])
        self.assertEqual(norm["metrics"]["precision"]["display"], "N/A")
        self.assertEqual(norm["metrics"]["generalization"]["display"], "0.7500")
        self.assertEqual(norm["metrics"]["simplicity"]["display"], "0.5000")


@unittest.skipIf(QApplication is None, "PySide6 is required for GUI Petri Net tests.")
class PetriNetGuiAndExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_petri_net_page_visualization_zoom_fit_and_png_svg_csv_export(self) -> None:
        df = _sepsis_like_df()
        page = PetriNetPage()
        page.resize(1280, 760)
        page.set_event_data(df)
        self.assertTrue(page.btn_discover.isEnabled())
        self.assertTrue(page.btn_compare.isEnabled())

        # Run both algorithms synchronously via adapters and feed into UI completion handler
        alpha_res = run_discovery_algorithm(df, ALGO_ALPHA)
        alpha_df = alpha_res.pop("clean_df")
        alpha_res["evaluation"] = run_model_evaluation(
            alpha_df,
            alpha_res["net"],
            alpha_res["initial_marking"],
            alpha_res["final_marking"],
            algorithm_name="Alpha Miner",
            soundness_timeout=None,
        )

        im_res = run_discovery_algorithm(df, ALGO_INDUCTIVE, noise_threshold=0.0)
        im_df = im_res.pop("clean_df")
        im_res["evaluation"] = run_model_evaluation(
            im_df,
            im_res["net"],
            im_res["initial_marking"],
            im_res["final_marking"],
            algorithm_name="Inductive Miner",
            soundness_timeout=None,
        )

        page._on_worker_completed({ALGO_ALPHA: alpha_res, ALGO_INDUCTIVE: im_res})
        self.assertEqual(page.cmp_table.rowCount(), 2)
        self.assertTrue(page.btn_export_png.isEnabled())
        self.assertTrue(page.btn_export_svg.isEnabled())
        self.assertIsNotNone(page.current_layout())

        # Test interactive controls: Zoom, Fit, Orientation, Place IDs, Search
        page._step_zoom(25)
        self.assertGreater(page.view.zoom_percent(), 15)
        fitted_pct = page.fit_view()
        self.assertGreaterEqual(fitted_pct, 15)
        page._on_orientation_changed("TB")
        self.assertEqual(page.current_layout()["stats"]["orientation"], "TB")
        page._on_orientation_changed("LR")
        page._on_place_labels_toggled(True)
        page._on_search_changed("CRP")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            png_path = page.export_png(tmp_dir / "sepsis_inductive.png")
            svg_path = page.export_svg(tmp_dir / "sepsis_inductive.svg")
            csv_path = page.export_results(tmp_dir / "sepsis_eval.csv")

            # Verify PNG magic bytes & non-blank rendered pixels
            self.assertIsNotNone(png_path)
            png_bytes = png_path.read_bytes()
            self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            img = QImage(str(png_path))
            self.assertFalse(img.isNull())
            self.assertGreater(img.width(), 100)
            self.assertGreater(img.height(), 100)

            # Verify SVG is valid vector markup
            self.assertIsNotNone(svg_path)
            svg_text = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)
            self.assertIn("</svg>", svg_text)

            # Verify CSV comparison summary has both Alpha & Inductive rows
            self.assertIsNotNone(csv_path)
            with csv_path.open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(
                {r["algorithm"] for r in rows},
                {"Alpha Miner", "Inductive Miner"},
            )

        # Verify N/A evaluation display does not crash
        page._populate_evaluation_panel(
            normalize_evaluation_result(
                {
                    "is_sound": False,
                    "soundness_reason": "Unsound workflow net.",
                    "metrics": {
                        "fitness": {"value": None, "reason": "Fitness failed"},
                        "precision": {"value": None, "reason": "Precision failed"},
                        "generalization": {"value": None, "reason": "Generalization failed"},
                        "simplicity": {"value": 0.42},
                    },
                }
            )
        )
        self.assertIn("Unsound", page.lbl_soundness_badge.text())
        self.assertIn("Fitness (N/A)", page.lbl_eval_notes.text())
        page.close()
        page.deleteLater()
        QApplication.processEvents()

    def test_main_window_integrates_petri_net_tab_without_breaking_stage1(self) -> None:
        win = MainWindow()
        tab_labels = [btn.text().strip() for btn in win.nav_buttons]
        self.assertIn("Petri Net", tab_labels)
        self.assertIn("Statistics", tab_labels)
        self.assertIn("Filters", tab_labels)
        self.assertIn("Settings", tab_labels)
        # No hardcoded BPIC17-only items cluttering the general sidebar
        for bpic_only in ("Fraud Rework", "Same-Officer Fraud", "Outcomes & Cycle Time"):
            self.assertNotIn(bpic_only, tab_labels)
        self.assertEqual(len(win.pages), 7)
        win.set_event_data(_sepsis_like_df(), path="sepsis_synthetic.xes")
        self.assertTrue(win.petri_net_page.btn_discover.isEnabled())
        win.apply_theme("light")
        win.apply_theme("dark")
        win.close()
        win.deleteLater()
        QApplication.processEvents()

    def test_universal_filters_and_column_validation_work_on_general_dataset(self) -> None:
        from ui.pages.column_mapping_page import ColumnMappingPage
        from ui.pages.filters_page import FilterRule, evaluate_filter_rules
        from utils.tabular_importer import ROLE_IGNORE

        df = _sepsis_like_df()
        # 1. Follower A -> B on Sepsis dataset (ER Registration -> Release A)
        r_fol = FilterRule(
            rule_id=1,
            kind="follower",
            params={"from_act": "ER Registration", "to_act": "Release A", "directly": False},
        )
        fdf, stats = evaluate_filter_rules(df, [r_fol])
        self.assertGreater(stats["kept_cases"], 0)
        self.assertLessEqual(stats["kept_cases"], stats["total_cases"])
        self.assertFalse(fdf.empty)

        # 2. Endpoints filter
        r_end = FilterRule(
            rule_id=2,
            kind="endpoints",
            params={"start_act": "ER Registration", "end_act": "Release A"},
        )
        _fdf2, stats2 = evaluate_filter_rules(df, [r_end])
        self.assertEqual(stats2["kept_cases"], stats["kept_cases"])

        # 3. Behind-the-scenes column validation detects missing Case ID cleanly
        col_page = ColumnMappingPage()
        col_page.set_raw_dataframe(df, source_path="sepsis.csv")
        self.assertEqual(col_page.validate_mapping_rules(), [])
        # Demote Case ID column to Ignore and verify rule error is caught
        for c_idx in range(col_page.model.columnCount()):
            col_page.model.set_role(c_idx, ROLE_IGNORE)
        issues = col_page.validate_mapping_rules()
        self.assertEqual(len(issues), 3)
        col_page.close()
        col_page.deleteLater()
        QApplication.processEvents()

    def test_fluxmine_reusable_feedback_components_and_primitives(self) -> None:
        from ui.flux_components import (
            EmptyErrorState,
            FluxQualityRing,
            FluxToggleSwitch,
            InlineLoader,
            ProcessProgress,
            StatusToast,
            ToastManager,
        )

        # 1. ProcessProgress (indeterminate -> determinate + cancel signal)
        cancelled: list[bool] = []
        prog = ProcessProgress(
            "Mining Petri Net",
            "Discovering Inductive Miner...",
            progress=None,
            cancellable=True,
        )
        prog.cancelled.connect(lambda: cancelled.append(True))
        self.assertIsNone(prog.track._progress)
        prog.set_progress(64.5)
        self.assertAlmostEqual(prog.track._progress, 64.5)
        self.assertEqual(prog.lbl_pct.text(), "64%")
        prog.btn_cancel.click()
        self.assertEqual(cancelled, [True])
        prog.stop()

        # 2. InlineLoader
        loader = InlineLoader("Computing model...")
        loader.start("Evaluating Soundness...")
        self.assertEqual(loader.lbl_text.text(), "Evaluating Soundness...")
        loader.stop()

        # 3. StatusToast & ToastManager
        retried: list[bool] = []
        closed: list[bool] = []
        toast = StatusToast(
            variant="warning",
            title="Large Event Log",
            description="Low-RAM mode enabled.",
            action_label="Retry",
        )
        toast.action_triggered.connect(lambda: retried.append(True))
        toast.closed.connect(lambda: closed.append(True))
        self.assertEqual(toast._variant, "warning")
        toast.btn_action.click()
        toast.btn_close.click()
        self.assertEqual(retried, [True])
        self.assertEqual(closed, [True])

        host = MainWindow()
        tm = ToastManager(host)
        t_item = tm.show_toast("success", "Discovery Complete", "Inductive Miner ready", duration_ms=0)
        self.assertEqual(len(tm._toasts), 1)
        tm._remove_toast(t_item)
        self.assertEqual(len(tm._toasts), 0)
        host.close()

        # 4. EmptyErrorState
        clicked: list[bool] = []
        empty = EmptyErrorState(
            state_type="error",
            title="Discovery Failed",
            description="Could not mine net.",
            button_label="Retry Discovery",
        )
        empty.action_clicked.connect(lambda: clicked.append(True))
        self.assertEqual(empty._state_type, "error")
        empty.btn_cta.click()
        self.assertEqual(clicked, [True])

        # 5. FluxQualityRing & FluxToggleSwitch
        ring = FluxQualityRing("Fitness")
        ring.set_metric(0.9234, "0.923", reason=None)
        self.assertEqual(ring._display, "0.923")
        ring.set_metric(None, "N/A", reason="Unsound model")
        self.assertEqual(ring._display, "N/A")
        self.assertIn("Unsound model", ring.toolTip())

        sw = FluxToggleSwitch(checked=True)
        self.assertTrue(sw.isChecked())
        sw.setChecked(False)
        self.assertFalse(sw.isChecked())

        for w in (prog, loader, toast, empty, ring, sw, host):
            w.deleteLater()
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
