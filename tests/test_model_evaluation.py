"""Pengujian unit untuk modul evaluasi model (Tahap 2)."""

from __future__ import annotations

import pandas as pd
import pm4py

from analysis.model_evaluation import (
    check_model_soundness,
    compare_models,
    evaluate_petri_net_model,
)


def _sample_event_df() -> pd.DataFrame:
    df = pd.DataFrame(
        [
            {
                "case:concept:name": "C1",
                "concept:name": "A",
                "time:timestamp": "2020-01-01T10:00:00+00:00",
            },
            {
                "case:concept:name": "C1",
                "concept:name": "B",
                "time:timestamp": "2020-01-01T10:05:00+00:00",
            },
            {
                "case:concept:name": "C1",
                "concept:name": "C",
                "time:timestamp": "2020-01-01T10:10:00+00:00",
            },
            {
                "case:concept:name": "C2",
                "concept:name": "A",
                "time:timestamp": "2020-01-02T10:00:00+00:00",
            },
            {
                "case:concept:name": "C2",
                "concept:name": "B",
                "time:timestamp": "2020-01-02T10:05:00+00:00",
            },
            {
                "case:concept:name": "C2",
                "concept:name": "C",
                "time:timestamp": "2020-01-02T10:10:00+00:00",
            },
        ]
    )
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_evaluate_inductive_miner_sound_model() -> None:
    """Model Inductive Miner pada log sederhana harus sound dan seluruh metrik bernilai float."""
    df = _sample_event_df()
    net, im, fm = pm4py.discover_petri_net_inductive(df, noise_threshold=0.0)

    res = evaluate_petri_net_model(df, net, im, fm, algorithm_name="Inductive Miner")
    assert res["algorithm"] == "Inductive Miner"
    assert res["soundness"]["is_sound"] is True
    assert res["soundness"]["status"] == "Sound"

    for metric_name in ("fitness", "precision", "generalization", "simplicity"):
        val = res["metrics"][metric_name]["value"]
        assert isinstance(val, float)
        assert 0.0 <= val <= 1.0


def test_compare_alpha_and_inductive_models() -> None:
    """compare_models mengembalikan evaluasi terstruktur untuk kedua algoritma."""
    df = _sample_event_df()
    net_a, im_a, fm_a = pm4py.discover_petri_net_alpha(df)
    net_i, im_i, fm_i = pm4py.discover_petri_net_inductive(df, noise_threshold=0.0)

    results = compare_models(
        df,
        [
            {
                "algorithm": "Alpha Miner",
                "net": net_a,
                "initial_marking": im_a,
                "final_marking": fm_a,
            },
            {
                "algorithm": "Inductive Miner",
                "net": net_i,
                "initial_marking": im_i,
                "final_marking": fm_i,
            },
        ],
    )
    assert len(results) == 2
    assert results[0]["algorithm"] == "Alpha Miner"
    assert results[1]["algorithm"] == "Inductive Miner"


def test_none_model_returns_na_with_reason() -> None:
    """Model None tidak crash dan mengembalikan 'N/A' beserta alasan."""
    df = _sample_event_df()
    res = evaluate_petri_net_model(df, None, None, None, algorithm_name="Alpha Miner")

    assert res["soundness"]["status"] == "N/A"
    assert res["soundness"]["reason"] is not None
    for metric_name in ("fitness", "precision", "generalization", "simplicity"):
        assert res["metrics"][metric_name]["value"] == "N/A"
        assert res["metrics"][metric_name]["reason"] is not None


def test_empty_log_returns_na_for_log_based_metrics() -> None:
    """Log kosong mengembalikan 'N/A' untuk metrik berbasis log tanpa crash."""
    df = _sample_event_df()
    net, im, fm = pm4py.discover_petri_net_inductive(df, noise_threshold=0.0)

    empty_df = df.iloc[0:0].copy()
    res = evaluate_petri_net_model(empty_df, net, im, fm, algorithm_name="Inductive Miner")

    assert res["soundness"]["status"] == "Sound"
    assert res["metrics"]["fitness"]["value"] == "N/A"
    assert res["metrics"]["precision"]["value"] == "N/A"
    assert res["metrics"]["generalization"]["value"] == "N/A"
    assert isinstance(res["metrics"]["simplicity"]["value"], float)


def test_check_model_soundness_handles_none() -> None:
    """check_model_soundness mengembalikan status N/A jika input None."""
    res = check_model_soundness(None, None, None)
    assert res["is_sound"] is None
    assert res["status"] == "N/A"
    assert res["reason"] is not None


def test_soundness_timeout_does_not_block_other_metrics() -> None:
    """Jika soundness melewati batas waktu, status N/A tetapi 4 metrik lain tetap dihitung."""
    df = _sample_event_df()
    net, im, fm = pm4py.discover_petri_net_inductive(df, noise_threshold=0.0)

    res = evaluate_petri_net_model(
        df,
        net,
        im,
        fm,
        algorithm_name="Inductive Miner",
        soundness_timeout=0.001,
    )

    assert res["soundness"]["is_sound"] is None
    assert res["soundness"]["status"] == "N/A"
    assert "melewati batas waktu" in (res["soundness"]["reason"] or "")
    assert any("melewati batas waktu" in w for w in res["warnings"])

    for metric_name in ("fitness", "precision", "generalization", "simplicity"):
        assert isinstance(res["metrics"][metric_name]["value"], float)
