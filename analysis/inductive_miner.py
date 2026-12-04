"""Implementasi Inductive Miner untuk process discovery menggunakan PM4Py.

Tahap 2 - bagian Ovi. Discovery dilakukan oleh PM4Py
(``pm4py.discover_petri_net_inductive``); modul ini hanya menyiapkan event log,
memanggil PM4Py dengan ``noise_threshold=0.0`` (baseline tugas), dan mengukur
waktu discovery. Bentuk hasil dibuat sama dengan ``analysis.alpha_miner`` agar
modul evaluasi dan GUI dapat memperlakukan kedua algoritma secara seragam.
"""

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

ALGORITHM_NAME = "Inductive Miner"
DEFAULT_NOISE_THRESHOLD = 0.0


def _prepare_event_log(event_df: pd.DataFrame) -> pd.DataFrame:
    """Validasi event_df, lalu kembalikan salinan yang siap dipakai PM4Py.

    Persiapan mengikuti kontrak data tim: atribut inti tidak boleh kosong,
    timestamp dikonversi ke UTC, dan event diurutkan stabil berdasarkan
    case -> timestamp -> urutan asli. Untuk DataFrame dari ``load_xes`` urutan
    ini sudah terpenuhi, sehingga langkah ini tidak mengubah urutan event dan
    kedua algoritma tetap memakai event log yang identik.
    """
    validate_event_dataframe(event_df)

    for attribute in (
        CASE_ID_ATTRIBUTE,
        ACTIVITY_ATTRIBUTE,
        TIMESTAMP_ATTRIBUTE,
    ):
        if event_df[attribute].isna().any():
            raise ValueError(
                f"Kolom '{attribute}' memiliki nilai kosong. "
                "Perbaiki data sebelum menjalankan Inductive Miner."
            )

    for attribute in (CASE_ID_ATTRIBUTE, ACTIVITY_ATTRIBUTE):
        blank_values = event_df[attribute].astype("string").str.strip().eq("")
        if blank_values.any():
            raise ValueError(
                f"Kolom '{attribute}' memiliki nilai kosong atau "
                "hanya berisi whitespace."
            )

    parsed_timestamps = pd.to_datetime(
        event_df[TIMESTAMP_ATTRIBUTE],
        errors="coerce",
        utc=True,
    )
    if parsed_timestamps.isna().any():
        invalid_count = int(parsed_timestamps.isna().sum())
        raise ValueError(
            f"Ditemukan {invalid_count} timestamp kosong atau tidak valid. "
            "Perbaiki timestamp sebelum menjalankan Inductive Miner."
        )

    event_data = event_df.copy()
    event_data[TIMESTAMP_ATTRIBUTE] = parsed_timestamps

    order_column = "__inductive_miner_event_order__"
    while order_column in event_data.columns:
        order_column = f"_{order_column}"
    event_data[order_column] = range(len(event_data))
    event_data = (
        event_data.sort_values(
            by=[CASE_ID_ATTRIBUTE, TIMESTAMP_ATTRIBUTE, order_column],
            kind="mergesort",
        )
        .drop(columns=order_column)
        .reset_index(drop=True)
    )
    return event_data


def discover_inductive_miner(
    event_df: pd.DataFrame,
    noise_threshold: float = DEFAULT_NOISE_THRESHOLD,
) -> dict[str, Any]:
    """Menemukan model Petri net menggunakan algoritma Inductive Miner.

    Args:
        event_df: DataFrame event log yang memiliki atribut case ID,
            activity, dan timestamp.
        noise_threshold: Ambang noise Inductive Miner, 0.0 sampai 1.0.
            Baseline tugas adalah ``0.0`` (nilai bawaan).

    Returns:
        Dictionary berisi ``algorithm``, ``net``, ``initial_marking``,
        ``final_marking``, ``discovery_time`` (detik, hanya proses discovery),
        ``case_count``, ``event_count``, ``parameters`` (parameter yang dipakai),
        dan ``pm4py_version``.

    Raises:
        TypeError: Jika input bukan Pandas DataFrame.
        ValueError: Jika data kosong, atribut wajib tidak valid, atau
            ``noise_threshold`` berada di luar rentang 0.0-1.0.
    """
    if isinstance(noise_threshold, bool) or not isinstance(
        noise_threshold, (int, float)
    ):
        raise TypeError("noise_threshold harus berupa angka antara 0.0 dan 1.0.")
    if not 0.0 <= float(noise_threshold) <= 1.0:
        raise ValueError(
            "noise_threshold harus berada pada rentang 0.0 sampai 1.0, "
            f"bukan {noise_threshold}."
        )
    noise_threshold = float(noise_threshold)

    event_data = _prepare_event_log(event_df)

    case_count = int(event_data[CASE_ID_ATTRIBUTE].nunique())
    event_count = int(len(event_data))

    # Waktu yang diukur hanya proses discovery (tanpa impor, validasi, render).
    # multi_processing=False: waktu lebih konsisten dan aman dipanggil dari
    # worker thread GUI (terutama di Windows).
    start_time = perf_counter()

    net, initial_marking, final_marking = pm4py.discover_petri_net_inductive(
        event_data,
        multi_processing=False,
        noise_threshold=noise_threshold,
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
        "parameters": {"noise_threshold": noise_threshold},
        "pm4py_version": str(getattr(pm4py, "__version__", "unknown")),
    }


__all__ = ["ALGORITHM_NAME", "DEFAULT_NOISE_THRESHOLD", "discover_inductive_miner"]
