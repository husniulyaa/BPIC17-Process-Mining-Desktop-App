"""Logika filter murni (tanpa Qt) untuk Time filtering dan Top-K variant.

Tahap 2 - bagian Ovi (soal A6 dan A7). Fungsi di sini menerima DataFrame kerja
``sub`` dengan kolom internal yang sama seperti ``ui.pages.filters_page``:

* ``_cid`` : case ID (str)
* ``_act`` : nama aktivitas (str)
* ``_ts``  : timestamp event (datetime64 UTC, hasil ``parse_event_timestamps``)

Fungsi mengembalikan himpunan case ID yang cocok. Filter memakai semantik
"case-level": jika case cocok, SEMUA event case tersebut dipertahankan oleh
``evaluate_filter_rules``.
"""

from __future__ import annotations

import pandas as pd

TIME_MODE_START_IN_RANGE = "start_in"
TIME_MODE_EVENT_AFTER = "event_after"
TIME_MODES = (TIME_MODE_START_IN_RANGE, TIME_MODE_EVENT_AFTER)


def _local_dates(ts: pd.Series, tz: str) -> pd.Series:
    """Konversi timestamp (UTC) ke tanggal kalender lokal pada zona waktu ``tz``."""
    ts = pd.to_datetime(ts, utc=True)
    return ts.dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()


def match_time_cases(
    sub: pd.DataFrame,
    *,
    mode: str,
    start: str,
    end: str,
    tz: str = "UTC",
) -> set[str]:
    """Case ID yang memenuhi kriteria waktu.

    * ``start_in``   : timestamp event PERTAMA case, pada tanggal lokal ``tz``,
      berada di antara ``start`` dan ``end`` (inklusif, format ``YYYY-MM-DD``).
    * ``event_after``: case punya minimal satu event pada tanggal lokal
      setelah ``end``.
    """
    if mode not in TIME_MODES:
        raise ValueError(f"Mode time filter tidak dikenal: {mode!r}")
    if sub.empty:
        return set()
    start_d = pd.Timestamp(start).normalize()
    end_d = pd.Timestamp(end).normalize()
    # Tanggal mulai hanya dipakai pada mode rentang; mode event_after hanya butuh end.
    if mode == TIME_MODE_START_IN_RANGE and start_d > end_d:
        raise ValueError("Tanggal mulai tidak boleh setelah tanggal akhir.")

    if mode == TIME_MODE_START_IN_RANGE:
        first_ts = sub.groupby("_cid", sort=False)["_ts"].min().dropna()
        first_day = _local_dates(first_ts, tz)
        ok = first_day[(first_day >= start_d) & (first_day <= end_d)].index
        return set(ok.astype(str))

    days = _local_dates(sub["_ts"], tz)
    later = (days > end_d).groupby(sub["_cid"], sort=False).any()
    return set(later[later].index.astype(str))


def variant_ranking(sub: pd.DataFrame) -> list[tuple[tuple[str, ...], int]]:
    """Variant (urutan nama aktivitas per case) terurut dari paling sering."""
    traces = sub.groupby("_cid", sort=False)["_act"].agg(tuple)
    vc = traces.value_counts()
    return [(variant, int(count)) for variant, count in vc.items()]


def has_tie_at_rank(ranking: list[tuple[tuple[str, ...], int]], k: int) -> bool:
    """True jika variant ke-k dan ke-(k+1) punya frekuensi sama (hasil top-K ambigu)."""
    return len(ranking) > k >= 1 and ranking[k][1] == ranking[k - 1][1]


def match_top_k_variant_cases(sub: pd.DataFrame, k: int) -> set[str]:
    """Case ID yang termasuk K variant dengan frekuensi tertinggi."""
    if sub.empty:
        return set()
    k = max(1, int(k))
    traces = sub.groupby("_cid", sort=False)["_act"].agg(tuple)
    keep = {variant for variant, _ in variant_ranking(sub)[:k]}
    mask = [trace in keep for trace in traces]
    return set(traces.index[mask].astype(str))


__all__ = [
    "TIME_MODES",
    "TIME_MODE_EVENT_AFTER",
    "TIME_MODE_START_IN_RANGE",
    "has_tie_at_rank",
    "match_time_cases",
    "match_top_k_variant_cases",
    "variant_ranking",
]