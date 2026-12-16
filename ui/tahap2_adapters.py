"""Integration adapters for Tahap 2 Process Discovery & Conformance modules.

Directly connects Farras's GUI (F11) with all merged Tahap 2 team modules:
- F08 (Nabkay): ``core.data_contract`` & ``core.dataset_loader``
- F09 (Husni): ``analysis.alpha_miner.discover_alpha_miner``
- F10 (Ovi): ``analysis.inductive_miner.discover_inductive_miner``
- F12 (Sulthon): ``analysis.model_evaluation.evaluate_petri_net_model``
"""

from __future__ import annotations

import math
from time import perf_counter
from typing import Any

import pandas as pd

from analysis.alpha_miner import discover_alpha_miner
from analysis.heuristics_miner import discover_heuristics_miner
from analysis.inductive_miner import discover_inductive_miner
from analysis.model_evaluation import (
    DEFAULT_SOUNDNESS_TIMEOUT,
    evaluate_petri_net_model,
)
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    REQUIRED_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
    parse_event_timestamps,
    validate_event_dataframe,
)

ALGO_ALPHA = "alpha"
ALGO_INDUCTIVE = "inductive"
ALGO_HEURISTICS = "heuristics"
GUI_SOUNDNESS_TIMEOUT = float(DEFAULT_SOUNDNESS_TIMEOUT)

ALGORITHM_LABELS: dict[str, str] = {
    ALGO_ALPHA: "Alpha Miner",
    ALGO_INDUCTIVE: "Inductive Miner",
    ALGO_HEURISTICS: "Heuristics Miner",
}


def get_module_integration_status() -> dict[str, str]:
    """Return active backend modules integrated for Tahap 2 (F08–F12)."""
    return {
        "preprocessing": "core.data_contract.parse_event_timestamps",
        "alpha_miner": "analysis.alpha_miner.discover_alpha_miner",
        "inductive_miner": "analysis.inductive_miner.discover_inductive_miner",
        "heuristics_miner": "analysis.heuristics_miner.discover_heuristics_miner",
        "evaluation": "analysis.model_evaluation.evaluate_petri_net_model",
    }


def prepare_discovery_dataframe(
    event_df: pd.DataFrame,
    *,
    apply_team_preprocessing: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return a clean, deterministically ordered DataFrame for discovery.

    Guarantees that Alpha Miner and Inductive Miner always run on the exact same
    cleaned columns and stable event ordering without mutating ``event_df``.
    """
    del apply_team_preprocessing  # Always apply shared deterministic contract
    validate_event_dataframe(event_df)
    raw_rows = len(event_df)
    total_attr_count = int(event_df.shape[1])

    # Slice to ONLY the 3 core discovery columns before copying to cut RAM by ~80%
    # on wide logs (BPIC17 19 cols / Sepsis 30+ cols) for 8 GB laptops.
    working = event_df.loc[:, list(REQUIRED_ATTRIBUTES)].copy()
    working[CASE_ID_ATTRIBUTE] = working[CASE_ID_ATTRIBUTE].astype("string").str.strip()
    working[ACTIVITY_ATTRIBUTE] = working[ACTIVITY_ATTRIBUTE].astype("string").str.strip()
    working[TIMESTAMP_ATTRIBUTE] = parse_event_timestamps(working[TIMESTAMP_ATTRIBUTE])

    valid_mask = (
        working[CASE_ID_ATTRIBUTE].notna()
        & working[CASE_ID_ATTRIBUTE].ne("")
        & working[ACTIVITY_ATTRIBUTE].notna()
        & working[ACTIVITY_ATTRIBUTE].ne("")
        & working[TIMESTAMP_ATTRIBUTE].notna()
    )
    dropped_rows = int((~valid_mask).sum())
    working = working.loc[valid_mask].copy()
    if working.empty:
        raise ValueError(
            "Tidak ada event valid tersisa setelah validasi Case ID, Activity, dan Timestamp."
        )

    # Convert StringDtype back to plain str/object for strict PM4Py compatibility
    working[CASE_ID_ATTRIBUTE] = working[CASE_ID_ATTRIBUTE].astype(str)
    working[ACTIVITY_ATTRIBUTE] = working[ACTIVITY_ATTRIBUTE].astype(str)

    order_col = "__tahap2_event_order__"
    while order_col in working.columns:
        order_col = f"_{order_col}"
    working[order_col] = range(len(working))
    working = (
        working.sort_values(
            by=[CASE_ID_ATTRIBUTE, TIMESTAMP_ATTRIBUTE, order_col],
            kind="mergesort",
        )
        .drop(columns=[order_col])
        .reset_index(drop=True)
    )

    info = {
        "source": "core.data_contract.parse_event_timestamps",
        "raw_events": int(raw_rows),
        "clean_events": int(len(working)),
        "dropped_events": dropped_rows,
        "case_count": int(working[CASE_ID_ATTRIBUTE].nunique()),
        "activity_count": int(working[ACTIVITY_ATTRIBUTE].nunique()),
        "attribute_count": total_attr_count,
    }
    return working, info


def run_discovery_algorithm(
    event_df: pd.DataFrame,
    algorithm_key: str,
    *,
    noise_threshold: float = 0.0,
    apply_team_preprocessing: bool = True,
) -> dict[str, Any]:
    """Run Alpha / Inductive / Heuristics Miner on the preprocessed log."""
    clean_df, prep_info = prepare_discovery_dataframe(
        event_df,
        apply_team_preprocessing=apply_team_preprocessing,
    )

    algo = str(algorithm_key).strip().lower()
    if algo in (ALGO_ALPHA, "alpha miner", "alpha_miner"):
        result = dict(discover_alpha_miner(clean_df))
        result.setdefault("algorithm", "Alpha Miner")
        result["algorithm_key"] = ALGO_ALPHA
        result.setdefault("parameters", {"mode": "default (parameter-free)"})
        result["source_module"] = "analysis.alpha_miner.discover_alpha_miner"
        result["preprocessing_info"] = prep_info
        result["clean_df"] = clean_df
        return result

    if algo in (ALGO_INDUCTIVE, "inductive miner", "inductive_miner"):
        nt = float(noise_threshold)
        result = dict(discover_inductive_miner(clean_df, noise_threshold=nt))
        result.setdefault("algorithm", "Inductive Miner")
        result["algorithm_key"] = ALGO_INDUCTIVE
        result.setdefault("parameters", {"noise_threshold": nt})
        result["source_module"] = "analysis.inductive_miner.discover_inductive_miner"
        result["preprocessing_info"] = prep_info
        result["clean_df"] = clean_df
        return result

    if algo in (ALGO_HEURISTICS, "heuristics miner", "heuristics_miner", "heuristic miner"):
        result = dict(discover_heuristics_miner(clean_df))
        result.setdefault("algorithm", "Heuristics Miner")
        result["algorithm_key"] = ALGO_HEURISTICS
        result["source_module"] = "analysis.heuristics_miner.discover_heuristics_miner"
        result["preprocessing_info"] = prep_info
        result["clean_df"] = clean_df
        return result

    raise ValueError(f"Algoritma discovery tidak dikenal: {algorithm_key!r}")


def _metric_entry(
    value: Any,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    if value is None:
        return {
            "value": None,
            "display": "N/A",
            "reason": reason or "Nilai metrik tidak tersedia.",
        }
    if isinstance(value, str):
        txt = value.strip()
        if not txt or txt.upper() == "N/A":
            return {
                "value": None,
                "display": "N/A",
                "reason": reason or "Nilai metrik tidak tersedia.",
            }
        try:
            num = float(txt)
        except ValueError:
            return {"value": None, "display": txt, "reason": reason}
    else:
        try:
            num = float(value)
        except (TypeError, ValueError):
            return {
                "value": None,
                "display": "N/A",
                "reason": reason or "Nilai metrik tidak valid.",
            }

    if math.isnan(num) or math.isinf(num):
        return {
            "value": None,
            "display": "N/A",
            "reason": reason or "Hasil perhitungan bernilai NaN/Inf.",
        }
    return {
        "value": num,
        "display": f"{num:.4f}",
        "reason": reason,
    }


def normalize_evaluation_result(
    raw: dict[str, Any],
    *,
    source_module: str = "",
) -> dict[str, Any]:
    """Normalize Sulthon's ``evaluate_petri_net_model`` output (or dict) for GUI."""
    sound_obj = raw.get("soundness") if isinstance(raw.get("soundness"), dict) else {}

    is_sound = sound_obj.get("is_sound", raw.get("is_sound"))
    if isinstance(is_sound, str):
        low = is_sound.strip().lower()
        is_sound = (
            True
            if low in ("true", "sound", "yes")
            else (False if low in ("false", "unsound", "no") else None)
        )

    soundness_status = sound_obj.get("status") or raw.get("soundness_status")
    if not soundness_status:
        if is_sound is True:
            soundness_status = "Sound"
        elif is_sound is False:
            soundness_status = "Unsound"
        else:
            soundness_status = "N/A"

    soundness_reason = (
        sound_obj.get("reason")
        or raw.get("soundness_reason")
        or raw.get("soundness_message")
        or raw.get("soundness_error")
        or ""
    )

    metrics_src = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else raw
    reasons_map = raw.get("reasons") if isinstance(raw.get("reasons"), dict) else {}
    errors_map = raw.get("errors") if isinstance(raw.get("errors"), dict) else {}

    normalized_metrics: dict[str, dict[str, Any]] = {}
    for key in ("fitness", "precision", "generalization", "simplicity"):
        item = metrics_src.get(key)
        if isinstance(item, dict):
            val = item.get("value", item.get("score"))
            rsn = (
                item.get("reason")
                or item.get("error")
                or reasons_map.get(key)
                or errors_map.get(key)
            )
            normalized_metrics[key] = _metric_entry(val, reason=rsn)
        else:
            rsn = (
                raw.get(f"{key}_reason")
                or raw.get(f"{key}_error")
                or reasons_map.get(key)
                or errors_map.get(key)
            )
            normalized_metrics[key] = _metric_entry(item, reason=rsn)

    warnings = list(raw.get("warnings") or [])
    return {
        "is_sound": is_sound,
        "soundness_status": str(soundness_status),
        "soundness_reason": str(soundness_reason),
        "metrics": normalized_metrics,
        "warnings": warnings,
        "evaluation_time": float(raw.get("evaluation_time") or 0.0),
        "source_module": source_module or str(raw.get("source_module") or ""),
    }


def run_model_evaluation(
    event_df: pd.DataFrame,
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    *,
    algorithm_name: str = "",
    soundness_timeout: float | None = GUI_SOUNDNESS_TIMEOUT,
) -> dict[str, Any]:
    """Run Sulthon's ``evaluate_petri_net_model`` and normalize for the GUI."""
    t0 = perf_counter()
    raw = evaluate_petri_net_model(
        event_log=event_df,
        net=net,
        initial_marking=initial_marking,
        final_marking=final_marking,
        algorithm_name=algorithm_name,
        soundness_timeout=soundness_timeout,
    )
    elapsed = perf_counter() - t0
    raw = dict(raw)
    raw.setdefault("evaluation_time", elapsed)
    return normalize_evaluation_result(
        raw,
        source_module="analysis.model_evaluation.evaluate_petri_net_model",
    )


__all__ = [
    "ALGO_ALPHA",
    "ALGO_HEURISTICS",
    "ALGO_INDUCTIVE",
    "ALGORITHM_LABELS",
    "get_module_integration_status",
    "normalize_evaluation_result",
    "prepare_discovery_dataframe",
    "run_discovery_algorithm",
    "run_model_evaluation",
]
