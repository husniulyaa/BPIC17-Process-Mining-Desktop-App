"""Implementasi Alpha Miner untuk process discovery menggunakan PM4Py."""

from __future__ import annotations

from time import perf_counter
from typing import Any

import pandas as pd
import pm4py

from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
    validate_event_dataframe,
)


def discover_alpha_miner(event_df: pd.DataFrame) -> dict[str, Any]:
    """Menemukan model Petri net menggunakan algoritma Alpha Miner.

    Args:
        event_df: DataFrame event log yang memiliki atribut case ID,
            activity, dan timestamp.

    Returns:
        Dictionary berisi algoritma, Petri net, initial marking,
        final marking, waktu discovery, jumlah case, dan jumlah event.

    Raises:
        TypeError: Jika input bukan Pandas DataFrame.
        ValueError: Jika data kosong atau atribut wajib tidak valid.
    """
    validate_event_dataframe(event_df)

    # Pastikan atribut wajib tidak memiliki nilai kosong.
    for attribute in (
        CASE_ID_ATTRIBUTE,
        ACTIVITY_ATTRIBUTE,
        TIMESTAMP_ATTRIBUTE,
    ):
        if event_df[attribute].isna().any():
            raise ValueError(
                f"Kolom '{attribute}' memiliki nilai kosong. "
                "Perbaiki data sebelum menjalankan Alpha Miner."
            )

    # Pastikan case ID dan activity tidak hanya berisi whitespace.
    for attribute in (CASE_ID_ATTRIBUTE, ACTIVITY_ATTRIBUTE):
        empty_values = (
            event_df[attribute]
            .astype("string")
            .str.strip()
            .eq("")
        )

        if empty_values.any():
            raise ValueError(
                f"Kolom '{attribute}' memiliki nilai kosong atau "
                "hanya berisi whitespace."
            )

    # Pastikan timestamp dapat dikonversi menjadi datetime.
    event_data = event_df.copy()

    parsed_timestamps = pd.to_datetime(
        event_data[TIMESTAMP_ATTRIBUTE],
        errors="coerce",
        utc=True,
    )

    if parsed_timestamps.isna().any():
        invalid_count = int(parsed_timestamps.isna().sum())

        raise ValueError(
            f"Ditemukan {invalid_count} timestamp kosong atau tidak valid. "
            "Perbaiki timestamp sebelum menjalankan Alpha Miner."
        )

    event_data[TIMESTAMP_ATTRIBUTE] = parsed_timestamps

    # Hitung informasi dataset sebelum proses discovery.
    case_count = int(event_data[CASE_ID_ATTRIBUTE].nunique())
    event_count = int(len(event_data))

    # Waktu yang diukur hanya proses discovery Alpha Miner.
    start_time = perf_counter()

    net, initial_marking, final_marking = (
        pm4py.discover_petri_net_alpha(
            event_data,
            case_id_key=CASE_ID_ATTRIBUTE,
            activity_key=ACTIVITY_ATTRIBUTE,
            timestamp_key=TIMESTAMP_ATTRIBUTE,
        )
    )

    discovery_time = perf_counter() - start_time

    return {
        "algorithm": "Alpha Miner",
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "discovery_time": float(discovery_time),
        "case_count": case_count,
        "event_count": event_count,
    }


__all__ = ["discover_alpha_miner"]