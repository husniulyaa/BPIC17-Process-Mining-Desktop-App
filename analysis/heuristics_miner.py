from __future__ import annotations

from time import perf_counter
from typing import Any

import pandas as pd
import pm4py

from analysis.inductive_miner import _prepare_event_log
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
)

ALGORITHM_NAME = "Heuristics Miner"
# Default PM4Py (pm4py.discover_petri_net_heuristics).
DEFAULT_DEPENDENCY_THRESHOLD = 0.5
DEFAULT_AND_THRESHOLD = 0.65
DEFAULT_LOOP_TWO_THRESHOLD = 0.5


def _validate_threshold(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} harus berupa angka antara 0.0 dan 1.0.")
    if not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{name} harus berada pada rentang 0.0 sampai 1.0, bukan {value}.")
    return float(value)


def discover_heuristics_miner(
    event_df: pd.DataFrame,
    dependency_threshold: float = DEFAULT_DEPENDENCY_THRESHOLD,
    and_threshold: float = DEFAULT_AND_THRESHOLD,
    loop_two_threshold: float = DEFAULT_LOOP_TWO_THRESHOLD,
) -> dict[str, Any]:
    """Menemukan Petri net dengan Heuristics Miner (parameter default PM4Py).

    Returns:
        Dictionary dengan key yang sama seperti ``discover_inductive_miner``:
        ``algorithm``, ``net``, ``initial_marking``, ``final_marking``,
        ``discovery_time`` (detik, hanya discovery), ``case_count``,
        ``event_count``, ``parameters``, ``pm4py_version``.
    """
    dependency_threshold = _validate_threshold("dependency_threshold", dependency_threshold)
    and_threshold = _validate_threshold("and_threshold", and_threshold)
    loop_two_threshold = _validate_threshold("loop_two_threshold", loop_two_threshold)

    event_data = _prepare_event_log(event_df)
    case_count = int(event_data[CASE_ID_ATTRIBUTE].nunique())
    event_count = int(len(event_data))

    start_time = perf_counter()
    net, initial_marking, final_marking = pm4py.discover_petri_net_heuristics(
        event_data,
        dependency_threshold=dependency_threshold,
        and_threshold=and_threshold,
        loop_two_threshold=loop_two_threshold,
        case_id_key=CASE_ID_ATTRIBUTE,
        activity_key=ACTIVITY_ATTRIBUTE,
        timestamp_key=TIMESTAMP_ATTRIBUTE,
    )
    discovery_time = perf_counter() - start_time

    return {
        "algorithm": ALGORITHM_NAME,
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "discovery_time": float(discovery_time),
        "case_count": case_count,
        "event_count": event_count,
        "parameters": {
            "dependency_threshold": dependency_threshold,
            "and_threshold": and_threshold,
            "loop_two_threshold": loop_two_threshold,
        },
        "pm4py_version": str(getattr(pm4py, "__version__", "unknown")),
    }


__all__ = [
    "ALGORITHM_NAME",
    "DEFAULT_AND_THRESHOLD",
    "DEFAULT_DEPENDENCY_THRESHOLD",
    "DEFAULT_LOOP_TWO_THRESHOLD",
    "discover_heuristics_miner",
]
