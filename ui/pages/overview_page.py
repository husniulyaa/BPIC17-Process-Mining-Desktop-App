"""FluxMine Statistics & Analytics page matching ``UI-fluxmine`` Figma layout.

Works dynamically on ANY event log dataset (Sepsis, BPIC17, CSV, XLSX, XES):
- Left ``EVENT LOG / Attributes`` sub-panel auto-populated from all columns of
  the loaded DataFrame with live search and unique-value counts.
- Top 4 Bento KPI cards (Total items, Max frequency, Mean frequency, Median
  case/step duration).
- Middle 2-column chart bento:
    * Left: ``Activity Distribution`` vertical emerald-to-lime bar chart with
      smooth cumulative-% Pareto overlay and 4-mode metric toggle
      (Frequency | Median duration | Mean duration | Aggregate duration).
    * Right: ``Resource Breakdown`` Donut chart with live legend (falls back
      cleanly to top categories when a dataset has no resource column).
- Bottom Bento table with filter tabs (All / First in case / Last in case),
  search bar, rank index (01, 02...), inline relative-frequency lime bars, and
  emerald duration-range capsule bars.

Preserves ``calculate_case_durations`` and ``_compute_statistics_bundle`` for
100% compatibility with ``tests/test_overview_page.py``.
"""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd
from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPointF,
    QRectF,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    OPTIONAL_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
    validate_event_dataframe,
)
from ui.disco_widgets import style_disco_table
from ui.flux_components import (
    EmptyErrorState,
    InlineLoader,
    get_theme_palette,
    make_flux_pixmap,
)
from ui.task_scheduler import GLOBAL_TASK_SCHEDULER
from utils.case_timeline import format_human_duration
from utils.exporter import export_rows_to_csv


# ---------------------------------------------------------------------------
# PURE DATA CALCULATIONS (Preserves test contracts + powers FluxMine charts)
# ---------------------------------------------------------------------------

def calculate_case_durations(event_df: pd.DataFrame) -> pd.DataFrame:
    """Return one start, end, and cycle-time row per case."""
    validate_event_dataframe(event_df, allow_empty=True)

    ts_col = event_df[TIMESTAMP_ATTRIBUTE]
    if isinstance(ts_col.dtype, pd.DatetimeTZDtype) and str(ts_col.dtype.tz) == "UTC":
        timestamps = ts_col
    else:
        try:
            timestamps = pd.to_datetime(
                ts_col, errors="coerce", utc=True, format="mixed"
            )
        except (TypeError, ValueError):
            timestamps = pd.to_datetime(ts_col, errors="coerce", utc=True)

    case_events = pd.DataFrame(
        {
            CASE_ID_ATTRIBUTE: event_df[CASE_ID_ATTRIBUTE].reset_index(drop=True),
            TIMESTAMP_ATTRIBUTE: timestamps.reset_index(drop=True),
        }
    )

    grouped = case_events.groupby(CASE_ID_ATTRIBUTE, sort=True, dropna=True)
    durations = grouped[TIMESTAMP_ATTRIBUTE].agg(
        start_time="min",
        end_time="max",
        valid_cnt="count",
        total_cnt="size",
    )
    invalid_cases = durations["valid_cnt"] < durations["total_cnt"]
    durations.loc[invalid_cases, ["start_time", "end_time"]] = pd.NaT
    durations = durations.drop(columns=["valid_cnt", "total_cnt"])
    durations["cycle_time"] = durations["end_time"] - durations["start_time"]
    return durations.reset_index()


def _friendly_attr_label(col: str) -> str:
    mapping = {
        ACTIVITY_ATTRIBUTE: "Activity",
        OPTIONAL_ATTRIBUTES[1]: "Resource",
        OPTIONAL_ATTRIBUTES[0]: "Lifecycle transition",
        "org:group": "Group / Department",
        CASE_ID_ATTRIBUTE: "Case ID",
    }
    return mapping.get(col, col)


def _compute_statistics_bundle(event_df: pd.DataFrame) -> dict[str, Any]:
    """Compute universal Statistics & Analytics payload without iterrows()."""
    validate_event_dataframe(event_df, allow_empty=True, validate_values=True)
    if event_df.empty:
        return {"empty": True}

    ts_col = event_df[TIMESTAMP_ATTRIBUTE]
    if isinstance(ts_col.dtype, pd.DatetimeTZDtype) and str(ts_col.dtype.tz) == "UTC":
        ts = ts_col
    else:
        try:
            ts = pd.to_datetime(ts_col, errors="coerce", utc=True, format="mixed")
        except (TypeError, ValueError):
            ts = pd.to_datetime(ts_col, errors="coerce", utc=True)

    valid_ts = ts.dropna()
    start_str = valid_ts.min().strftime("%d.%m.%Y %H:%M") if not valid_ts.empty else "—"
    end_str = valid_ts.max().strftime("%d.%m.%Y %H:%M") if not valid_ts.empty else "—"

    res_col = OPTIONAL_ATTRIBUTES[1]  # org:resource
    lc_col = OPTIONAL_ATTRIBUTES[0]   # lifecycle:transition
    has_res = res_col in event_df.columns
    has_group = "org:group" in event_df.columns

    total_events = len(event_df)
    cids = pd.Categorical(event_df[CASE_ID_ATTRIBUTE].astype(str))
    acts = pd.Categorical(
        event_df[ACTIVITY_ATTRIBUTE]
        .where(event_df[ACTIVITY_ATTRIBUTE].notna(), "(missing)")
        .astype(str)
    )
    total_cases = int(len(cids.categories))
    total_activities = int(len(acts.categories))
    total_resources = int(event_df[res_col].dropna().nunique()) if has_res else 0

    time.sleep(0)

    # Sort by case + timestamp to compute exact per-event waiting/step duration
    work = pd.DataFrame(
        {
            "cid": cids,
            "act": acts,
            "ts": ts.reset_index(drop=True),
        }
    )
    work = work.sort_values(["cid", "ts"], kind="mergesort")
    same_case = work["cid"] == work["cid"].shift(1)
    step_sec = (work["ts"] - work["ts"].shift(1)).dt.total_seconds().where(same_case, 0.0)
    work["step_sec"] = step_sec.clip(lower=0.0).fillna(0.0)

    grp_case = work.groupby("cid", sort=False, observed=True)
    case_agg = grp_case.agg(
        events=("act", "size"),
        started=("ts", "min"),
        finished=("ts", "max"),
        first_act=("act", "first"),
        last_act=("act", "last"),
    )
    case_dur_sec = (case_agg["finished"] - case_agg["started"]).dt.total_seconds().dropna()
    median_case_sec = float(case_dur_sec.median()) if not case_dur_sec.empty else 0.0
    mean_case_sec = float(case_dur_sec.mean()) if not case_dur_sec.empty else 0.0

    first_set = set(case_agg["first_act"].astype(str).unique())
    last_set = set(case_agg["last_act"].astype(str).unique())

    time.sleep(0)

    # Activity aggregation table (Frequency, Relative %, Median, Mean, Aggregate, Range)
    act_grp = work.groupby("act", sort=False, observed=True)["step_sec"].agg(
        freq="size",
        median_sec="median",
        mean_sec="mean",
        sum_sec="sum",
        p90_sec=lambda s: float(np.percentile(s.to_numpy(dtype=float), 90)) if len(s) else 0.0,
    ).sort_values("freq", ascending=False)

    max_p90 = float(act_grp["p90_sec"].max()) if not act_grp.empty else 1.0
    max_p90 = max(max_p90, 1.0)

    activity_rows: list[dict[str, Any]] = []
    for act_name, row in act_grp.iterrows():
        name_str = str(act_name)
        freq = int(row["freq"])
        rel = (freq / total_events * 100.0) if total_events else 0.0
        med_s = float(row["median_sec"]) if pd.notna(row["median_sec"]) else 0.0
        mean_s = float(row["mean_sec"]) if pd.notna(row["mean_sec"]) else 0.0
        sum_s = float(row["sum_sec"]) if pd.notna(row["sum_sec"]) else 0.0
        p90_s = float(row["p90_sec"]) if pd.notna(row["p90_sec"]) else 0.0
        range_end = min(1.0, max(0.08, p90_s / max_p90)) if max_p90 > 0 else 0.2
        range_start = min(range_end * 0.65, max(0.0, (med_s / max_p90) * 0.4))
        activity_rows.append(
            {
                "name": name_str,
                "freq": freq,
                "freq_str": f"{freq:,}",
                "rel_pct": rel,
                "rel_str": f"{rel:.1f}%",
                "median_sec": med_s,
                "median_str": format_human_duration(med_s) if med_s > 0 else "instant",
                "mean_sec": mean_s,
                "mean_str": format_human_duration(mean_s) if mean_s > 0 else "instant",
                "sum_sec": sum_s,
                "range_start": range_start,
                "range_end": range_end,
                "is_first": name_str in first_set,
                "is_last": name_str in last_set,
            }
        )

    # Dynamic event attribute discovery (ALL columns except timestamp & case id)
    attr_catalog: list[dict[str, Any]] = []
    attr_tables: dict[str, list[dict[str, Any]]] = {ACTIVITY_ATTRIBUTE: activity_rows}

    preferred_order = [ACTIVITY_ATTRIBUTE, res_col, lc_col, "org:group"]
    other_cols = [
        c
        for c in event_df.columns
        if c not in preferred_order and c not in (CASE_ID_ATTRIBUTE, TIMESTAMP_ATTRIBUTE)
    ]
    ordered_cols = [c for c in preferred_order if c in event_df.columns] + other_cols

    for col in ordered_cols:
        s = event_df[col]
        is_numeric = pd.api.types.is_numeric_dtype(s)
        uniq = int(s.dropna().nunique())
        badge = "#" if (is_numeric and uniq > 100) else str(uniq)
        attr_catalog.append(
            {
                "col": col,
                "label": _friendly_attr_label(col),
                "count_badge": badge,
                "unique_count": uniq,
                "is_numeric": is_numeric,
            }
        )
        if col != ACTIVITY_ATTRIBUTE:
            vc = s.fillna("(missing)").astype(str).value_counts().head(200)
            rows_c: list[dict[str, Any]] = []
            max_f = int(vc.iloc[0]) if len(vc) else 1
            for val, cnt in vc.items():
                freq_i = int(cnt)
                rel_p = (freq_i / total_events * 100.0) if total_events else 0.0
                rows_c.append(
                    {
                        "name": str(val),
                        "freq": freq_i,
                        "freq_str": f"{freq_i:,}",
                        "rel_pct": rel_p,
                        "rel_str": f"{rel_p:.1f}%",
                        "median_sec": 0.0,
                        "median_str": "—",
                        "mean_sec": 0.0,
                        "mean_str": "—",
                        "sum_sec": float(freq_i),
                        "range_start": 0.0,
                        "range_end": max(0.08, freq_i / max(1, max_f)),
                        "is_first": True,
                        "is_last": True,
                    }
                )
            attr_tables[col] = rows_c

    # Resource / Group Donut Breakdown (general-purpose!)
    donut_title = "Resource Breakdown"
    donut_eyebrow = "PEOPLE & TEAMS"
    donut_unit = "resources"
    donut_col = res_col if has_res else ("org:group" if has_group else ACTIVITY_ATTRIBUTE)
    if donut_col == "org:group":
        donut_title = "Department Breakdown"
        donut_unit = "groups"
    elif donut_col == ACTIVITY_ATTRIBUTE:
        donut_title = "Top Activities Share"
        donut_eyebrow = "WORKLOAD SHARE"
        donut_unit = "activities"

    d_series = event_df[donut_col].dropna().astype(str)
    d_vc = d_series.value_counts()
    donut_total_unique = int(len(d_vc))
    donut_total_events = int(d_vc.sum()) or 1
    donut_slices: list[tuple[str, float]] = []
    top_3 = d_vc.head(3)
    top_sum = 0
    for k, v in top_3.items():
        pct = float(v) / donut_total_events * 100.0
        donut_slices.append((str(k), pct))
        top_sum += int(v)
    rem = donut_total_events - top_sum
    if rem > 0:
        donut_slices.append(("Other", float(rem) / donut_total_events * 100.0))

    # Preserve exact KPI keys required by tests/test_overview_page.py
    kpis = {
        "events": f"{total_events:,}",
        "cases": f"{total_cases:,}",
        "activities": f"{total_activities:,}",
        "attributes": f"{event_df.shape[1]:,}",
        "resources": f"{total_resources:,}" if has_res else "N/A",
        "median_dur": format_human_duration(median_case_sec) if median_case_sec > 0 else "0s",
        "mean_dur": format_human_duration(mean_case_sec) if mean_case_sec > 0 else "0s",
        "start": start_str,
        "end": end_str,
    }

    return {
        "empty": False,
        "kpis": kpis,
        "total_events": total_events,
        "total_cases": total_cases,
        "median_case_sec": median_case_sec,
        "attributes": attr_catalog,
        "attr_tables": attr_tables,
        "donut": {
            "eyebrow": donut_eyebrow,
            "title": donut_title,
            "center_value": f"{donut_total_unique:,}",
            "center_unit": donut_unit,
            "slices": donut_slices,
        },
    }


# ---------------------------------------------------------------------------
# CUSTOM FLUXMINE CHARTS & VISUAL CARDS (EXACT FIGMA SCREENSHOT 1)
# ---------------------------------------------------------------------------

class _StatBentoCard(QFrame):
    """Top KPI Bento card matching ``UI-fluxmine`` StatCard."""

    def __init__(
        self,
        eyebrow: str,
        icon_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("discoWhitePanel")
        self._icon_name = icon_name
        self.setMinimumHeight(104)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self.lbl_eyebrow = QLabel(eyebrow.upper())
        self.lbl_eyebrow.setObjectName("sectionLabel")
        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(28, 28)
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.lbl_eyebrow, 1)
        top.addWidget(self.lbl_icon)
        lay.addLayout(top)

        self.lbl_value = QLabel("—")
        lay.addWidget(self.lbl_value)

        self.lbl_detail = QLabel("")
        lay.addWidget(self.lbl_detail)
        self.refresh_theme()

    def set_data(self, eyebrow: str, value: str, detail: str, is_pill: bool = False) -> None:
        self.lbl_eyebrow.setText(eyebrow.upper())
        self.lbl_value.setText(value)
        self.lbl_detail.setText(detail)
        self._is_pill = is_pill
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_theme_palette()
        self.lbl_icon.setStyleSheet(
            f"background: {pal['inset']}; border: 1px solid {pal['border']}; border-radius: 7px;"
        )
        self.lbl_icon.setPixmap(make_flux_pixmap(self._icon_name, pal["accent"], 14))
        self.lbl_value.setStyleSheet(
            f"font-size: 22px; font-weight: 800; color: {pal['text']}; letter-spacing: -0.4px;"
        )
        if getattr(self, "_is_pill", False) and self.lbl_detail.text():
            self.lbl_detail.setStyleSheet(
                f"font-size: 10px; font-weight: 700; color: {pal['accent']};"
            )
        else:
            self.lbl_detail.setStyleSheet(
                f"font-size: 10px; color: {pal['text_muted']};"
            )


class _FluxParetoChart(QWidget):
    """Vertical emerald->lime bar chart with smooth cumulative-% Pareto curve."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(215)
        self._labels: list[str] = []
        self._values: list[float] = []
        self._metric_label = "Frequency"

    def set_series(
        self,
        labels: list[str],
        values: list[float],
        metric_label: str,
    ) -> None:
        self._labels = list(labels[:10])
        self._values = [max(0.0, float(v)) for v in values[:10]]
        self._metric_label = metric_label
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        w, h = float(self.width()), float(self.height())
        if w < 60 or h < 60:
            return

        left, top, right, bottom = 46.0, 14.0, 16.0, 28.0
        cw = max(10.0, w - left - right)
        ch = max(10.0, h - top - bottom)

        # Horizontal grid lines + Y labels
        max_v = max(self._values) if self._values else 1.0
        if max_v <= 0:
            max_v = 1.0

        p.setFont(QFont("Segoe UI", 8))
        for i in range(5):
            frac = i / 4.0
            y = top + ch * (1.0 - frac)
            p.setPen(QPen(QColor(pal["border"]), 0.9))
            p.drawLine(QPointF(left, y), QPointF(w - right, y))

            tick_val = max_v * frac
            lbl = self._fmt_tick(tick_val)
            p.setPen(QColor(pal["text_subtle"]))
            p.drawText(
                QRectF(0.0, y - 8.0, left - 8.0, 16.0),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                lbl,
            )

        n = len(self._values)
        if n == 0:
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(
                QRectF(left, top, cw, ch),
                int(Qt.AlignmentFlag.AlignCenter),
                "Load an event log to visualize distribution",
            )
            return

        slot = cw / max(1, n)
        bar_w = min(34.0, max(12.0, slot * 0.48))
        total_sum = sum(self._values) or 1.0
        cum = 0.0
        pareto_pts: list[QPointF] = []

        fm = QFontMetrics(QFont("Segoe UI", 8))
        for i, (lab, val) in enumerate(zip(self._labels, self._values)):
            cx = left + slot * (i + 0.5)
            bh = max(3.0, (val / max_v) * (ch - 8.0))
            by = top + ch - bh

            grad = QLinearGradient(cx, top + ch, cx, by)
            grad.setColorAt(0.0, QColor("#2D7E5D"))
            grad.setColorAt(1.0, QColor(pal["accent"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.setOpacity(max(0.42, 1.0 - i * 0.055))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(cx - bar_w / 2.0, by, bar_w, bh), 4.0, 4.0)
            p.setOpacity(1.0)

            cum += val
            pct = min(1.0, cum / total_sum)
            py = top + ch - pct * (ch - 10.0)
            pareto_pts.append(QPointF(cx, py))

            # X-axis labels (every bar if <=6 else spaced cleanly)
            if n <= 6 or i % 2 == 0 or i == n - 1:
                short = fm.elidedText(lab, Qt.TextElideMode.ElideRight, int(max(44, slot * 1.4)))
                p.setPen(QColor(pal["text_subtle"]))
                p.drawText(
                    QRectF(cx - slot * 0.75, top + ch + 5.0, slot * 1.5, 18.0),
                    int(Qt.AlignmentFlag.AlignCenter),
                    short,
                )

        # Smooth cumulative-% Pareto curve + subtle translucent area
        if len(pareto_pts) >= 2:
            line = QPainterPath(pareto_pts[0])
            for idx in range(1, len(pareto_pts)):
                prev_pt = pareto_pts[idx - 1]
                cur_pt = pareto_pts[idx]
                mid_x = (prev_pt.x() + cur_pt.x()) / 2.0
                line.cubicTo(QPointF(mid_x, prev_pt.y()), QPointF(mid_x, cur_pt.y()), cur_pt)

            area = QPainterPath(line)
            area.lineTo(pareto_pts[-1].x(), top + ch)
            area.lineTo(pareto_pts[0].x(), top + ch)
            area.closeSubpath()

            ag = QLinearGradient(0, top, 0, top + ch)
            c_top = QColor(pal["accent"])
            c_top.setAlpha(42)
            c_bot = QColor(pal["accent"])
            c_bot.setAlpha(0)
            ag.setColorAt(0.0, c_top)
            ag.setColorAt(1.0, c_bot)
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(area, ag)

            p.setPen(QPen(QColor("#D9FF73" if pal["name"] == "dark" else pal["accent"]), 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(line)

    def _fmt_tick(self, val: float) -> str:
        if "duration" in self._metric_label.lower():
            return format_human_duration(val) if val >= 1 else "0s"
        if val >= 1_000_000:
            return f"{val / 1_000_000:.1f}M"
        if val >= 1_000:
            return f"{val / 1_000:.0f}k"
        return str(int(round(val)))


class _FluxDonutChart(QWidget):
    """Resource / Category Breakdown Donut chart matching Screenshot 1."""

    _SLICE_COLORS = ["#C2FF3D", "#55DB8A", "#E5E7EB", "#4B5563"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(140)
        self._center_val = "0"
        self._center_unit = "resources"
        self._slices: list[tuple[str, float]] = []

    def set_donut(
        self,
        center_val: str,
        center_unit: str,
        slices: list[tuple[str, float]],
    ) -> None:
        self._center_val = center_val
        self._center_unit = center_unit
        self._slices = list(slices[:4])
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = min(self.width(), self.height()) * 0.40
        thickness = max(12.0, radius * 0.30)
        rect = QRectF(cx - radius, cy - radius, 2.0 * radius, 2.0 * radius)

        # Base ring
        p.setPen(QPen(QColor(pal["border_strong"]), thickness))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)

        start_angle = 90.0 * 16.0
        colors = (
            ["#C2FF3D", "#55DB8A", "#E5E7EB", "#4B5563"]
            if pal["name"] == "dark"
            else ["#059669", "#34D399", "#3F3F46", "#CBD5E1"]
        )
        for idx, (_name, pct) in enumerate(self._slices):
            span = -int(round((pct / 100.0) * 360.0 * 16.0))
            if span == 0:
                continue
            pen = QPen(QColor(colors[idx % len(colors)]), thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawArc(rect, int(start_angle), span)
            start_angle += span

        # Center figure
        p.setPen(QColor(pal["text"]))
        p.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        p.drawText(
            QRectF(cx - radius, cy - 18.0, 2.0 * radius, 24.0),
            int(Qt.AlignmentFlag.AlignCenter),
            self._center_val,
        )
        p.setPen(QColor(pal["text_muted"]))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(
            QRectF(cx - radius, cy + 7.0, 2.0 * radius, 16.0),
            int(Qt.AlignmentFlag.AlignCenter),
            self._center_unit,
        )


# ---------------------------------------------------------------------------
# TABLE MODEL & CUSTOM DELEGATES (RELATIVE FREQUENCY + DURATION RANGE BARS)
# ---------------------------------------------------------------------------

class _FluxStatsTableModel(QAbstractTableModel):
    HEADERS = (
        "ACTIVITY NAME",
        "FREQUENCY",
        "RELATIVE FREQUENCY",
        "MEDIAN DURATION",
        "MEAN DURATION",
        "DURATION RANGE",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._first_header = "ACTIVITY NAME"

    def set_rows(self, rows: list[dict[str, Any]], first_header: str = "ACTIVITY NAME") -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self._first_header = first_header.upper()
        self.endResetModel()

    def rows(self) -> list[dict[str, Any]]:
        return list(self._rows)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if section == 0:
                return self._first_header
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return f"{index.row() + 1:02d}   {row['name']}"
            if col == 1:
                return row["freq_str"]
            if col == 2:
                return row["rel_str"]
            if col == 3:
                return row["median_str"]
            if col == 4:
                return row["mean_str"]
            return ""
        if role == Qt.ItemDataRole.UserRole:
            if col == 0:
                return row["name"]
            if col == 1:
                return row["freq"]
            if col == 2:
                return row["rel_pct"]
            if col == 3:
                return row["median_sec"]
            if col == 4:
                return row["mean_sec"]
            return (row["range_start"], row["range_end"])
        return None


class _RelFreqDelegate(QStyledItemDelegate):
    """Paints percentage text + slim FluxMine lime bar (col 2)."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        painter.save()
        pal = get_theme_palette()
        r = option.rect
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        pct = float(index.data(Qt.ItemDataRole.UserRole) or 0.0)

        painter.setFont(QFont("Segoe UI", 9))
        painter.setPen(QColor(pal["text_secondary"]))
        painter.drawText(
            QRectF(r.left() + 8, r.top(), 46, r.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )

        bar_x = r.left() + 58
        bar_w = max(24.0, r.width() - 72.0)
        bar_y = r.center().y() - 2.0
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal["border"]))
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, 4.0), 2.0, 2.0)

        fill_w = max(3.0, bar_w * min(1.0, pct / 100.0))
        painter.setBrush(QColor(pal["accent"]))
        painter.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, 4.0), 2.0, 2.0)
        painter.restore()


class _RangeBarDelegate(QStyledItemDelegate):
    """Paints emerald horizontal duration-range capsule bar (col 5)."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        r = option.rect
        rng = index.data(Qt.ItemDataRole.UserRole)
        s_frac, e_frac = rng if isinstance(rng, tuple) else (0.0, 0.2)

        track_x = r.left() + 10.0
        track_w = max(30.0, r.width() - 20.0)
        track_y = r.center().y() - 2.5

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal["border"]))
        painter.drawRoundedRect(QRectF(track_x, track_y, track_w, 5.0), 2.5, 2.5)

        seg_x = track_x + track_w * s_frac
        seg_w = max(8.0, track_w * max(0.06, e_frac - s_frac))
        grad = QLinearGradient(seg_x, track_y, seg_x + seg_w, track_y)
        grad.setColorAt(0.0, QColor("#2D7E5D"))
        grad.setColorAt(1.0, QColor(pal["emerald"]))
        painter.setBrush(grad)
        painter.drawRoundedRect(QRectF(seg_x, track_y, min(seg_w, track_x + track_w - seg_x), 5.0), 2.5, 2.5)
        painter.restore()


# ---------------------------------------------------------------------------
# MAIN STATISTICS & ANALYTICS PAGE (OVERVIEWPAGE)
# ---------------------------------------------------------------------------

class OverviewPage(QWidget):
    """FluxMine Statistics & Analytics page matching Figma Screenshot 1."""

    open_case_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Statistics & Analytics")
        self.event_df: pd.DataFrame | None = None
        self._bundle: dict[str, Any] | None = None
        self._dirty = False
        self._selected_attr = ACTIVITY_ATTRIBUTE
        self._metric_mode = "freq"  # freq | median | mean | sum
        self._table_filter = "all"  # all | first | last

        self._build_ui()
        self.refresh_theme()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ============================================ LEFT ATTRIBUTE PANEL
        self.attr_panel = QFrame(self)
        self.attr_panel.setObjectName("fluxSidebar")
        self.attr_panel.setFixedWidth(218)
        ap_lay = QVBoxLayout(self.attr_panel)
        ap_lay.setContentsMargins(14, 16, 14, 14)
        ap_lay.setSpacing(10)

        lbl_ev = QLabel("EVENT LOG")
        lbl_ev.setObjectName("sectionLabel")
        lbl_at = QLabel("Attributes")
        lbl_at.setStyleSheet("font-size: 16px; font-weight: 700;")
        self._lbl_attr_heading = lbl_at
        ap_lay.addWidget(lbl_ev)
        ap_lay.addWidget(lbl_at)

        self.txt_attr_search = QLineEdit()
        self.txt_attr_search.setPlaceholderText("Find attribute")
        self.txt_attr_search.textChanged.connect(self._filter_attributes)
        ap_lay.addWidget(self.txt_attr_search)

        lbl_list = QLabel("EVENT ATTRIBUTES")
        lbl_list.setObjectName("sectionLabel")
        ap_lay.addWidget(lbl_list)

        self.attr_list = QListWidget(self.attr_panel)
        self.attr_list.setFrameShape(QFrame.Shape.NoFrame)
        self.attr_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attr_list.currentRowChanged.connect(self._on_attr_selected)
        ap_lay.addWidget(self.attr_list, 1)

        self.lbl_attr_footer = QLabel("0 attributes available")
        self.lbl_attr_footer.setObjectName("pageSubtitle")
        ap_lay.addWidget(self.lbl_attr_footer)
        root.addWidget(self.attr_panel)

        # ============================================ RIGHT DASHBOARD SCROLL
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        dash = QWidget()
        dash.setMinimumWidth(0)
        d_lay = QVBoxLayout(dash)
        d_lay.setContentsMargins(18, 16, 18, 20)
        d_lay.setSpacing(14)

        # Title Row
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(1)
        ey = QLabel("OVERVIEW")
        ey.setObjectName("sectionLabel")
        self.lbl_view_title = QLabel("Statistics && Analytics".replace("&&", "&"))
        self.lbl_view_title.setObjectName("pageTitle")
        t_col.addWidget(ey)
        t_col.addWidget(self.lbl_view_title)
        hdr.addLayout(t_col, 1)

        self.inline_loader = InlineLoader("Analyzing event log…", dash)
        self.inline_loader.hide()
        hdr.addWidget(self.inline_loader)

        self.lbl_analyzed = QLabel("● Dataset ready")
        self.lbl_analyzed.setObjectName("pageSubtitle")
        hdr.addWidget(self.lbl_analyzed)
        d_lay.addLayout(hdr)

        # Empty State (shown when no data loaded)
        self.empty_state = EmptyErrorState(
            "empty",
            "No Event Log Loaded",
            "Open any XES, CSV, Excel, or JSON event log from the top-left Dataset menu to inspect universal statistics & analytics.",
            parent=dash,
        )
        d_lay.addWidget(self.empty_state)

        # Main Dashboard Body (hidden when empty)
        self.body_widget = QWidget(dash)
        b_lay = QVBoxLayout(self.body_widget)
        b_lay.setContentsMargins(0, 0, 0, 0)
        b_lay.setSpacing(14)

        # Row 1: 4 Equal KPI Bento Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_total = _StatBentoCard("TOTAL ACTIVITIES", "stats", self.body_widget)
        self.card_max = _StatBentoCard("MAX FREQUENCY", "arrow", self.body_widget)
        self.card_mean = _StatBentoCard("MEAN FREQUENCY", "animation", self.body_widget)
        self.card_median = _StatBentoCard("MEDIAN DURATION", "cases", self.body_widget)
        for c in (self.card_total, self.card_max, self.card_mean, self.card_median):
            c.setMinimumWidth(0)
            c.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            kpi_row.addWidget(c, 1)
        b_lay.addLayout(kpi_row)

        # Row 2: 2-Column Charts Grid (~66% Distribution | 34% Resource Donut)
        charts_row = QHBoxLayout()
        charts_row.setSpacing(12)

        # Left Bento Card: Distribution + Pareto
        dist_card = QFrame(self.body_widget)
        dist_card.setObjectName("discoWhitePanel")
        dist_card.setMinimumWidth(0)
        dist_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        dc_lay = QVBoxLayout(dist_card)
        dc_lay.setContentsMargins(16, 14, 16, 12)
        dc_lay.setSpacing(8)

        dc_hdr = QHBoxLayout()
        dc_t = QVBoxLayout()
        dc_t.setSpacing(1)
        self.lbl_dist_eyebrow = QLabel("ACTIVITY PERFORMANCE")
        self.lbl_dist_eyebrow.setObjectName("sectionLabel")
        self.lbl_dist_title = QLabel("Activity Distribution")
        self.lbl_dist_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        dc_t.addWidget(self.lbl_dist_eyebrow)
        dc_t.addWidget(self.lbl_dist_title)
        dc_hdr.addLayout(dc_t, 1)

        # 4-way metric pills matching Figma Screenshot 1
        self._metric_group = QButtonGroup(self)
        self._metric_group.setExclusive(True)
        metric_specs = [
            ("freq", "Frequency"),
            ("median", "Median"),
            ("mean", "Mean"),
            ("sum", "Aggregate"),
        ]
        m_wrap = QHBoxLayout()
        m_wrap.setSpacing(4)
        for idx, (m_key, m_lbl) in enumerate(metric_specs):
            btn = QPushButton(m_lbl)
            btn.setObjectName("metricPill")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            self._metric_group.addButton(btn, idx)
            btn.clicked.connect(lambda _c=False, k=m_key: self._set_metric_mode(k))
            m_wrap.addWidget(btn)
        dc_hdr.addLayout(m_wrap)
        dc_lay.addLayout(dc_hdr)

        self.chart = _FluxParetoChart(dist_card)
        dc_lay.addWidget(self.chart, 1)
        charts_row.addWidget(dist_card, 7)

        # Right Bento Card: Resource Breakdown Donut
        res_card = QFrame(self.body_widget)
        res_card.setObjectName("discoWhitePanel")
        res_card.setMinimumWidth(220)
        res_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        rc_lay = QVBoxLayout(res_card)
        rc_lay.setContentsMargins(16, 14, 16, 14)
        rc_lay.setSpacing(8)

        self.lbl_donut_eyebrow = QLabel("PEOPLE & TEAMS")
        self.lbl_donut_eyebrow.setObjectName("sectionLabel")
        self.lbl_donut_title = QLabel("Resource Breakdown")
        self.lbl_donut_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        rc_lay.addWidget(self.lbl_donut_eyebrow)
        rc_lay.addWidget(self.lbl_donut_title)

        self.donut = _FluxDonutChart(res_card)
        rc_lay.addWidget(self.donut, 1)

        self.legend_layout = QVBoxLayout()
        self.legend_layout.setSpacing(6)
        rc_lay.addLayout(self.legend_layout)
        charts_row.addWidget(res_card, 4)

        b_lay.addLayout(charts_row)

        # Row 3: Full-Width Table Bento Card
        tbl_card = QFrame(self.body_widget)
        tbl_card.setObjectName("discoWhitePanel")
        tbl_card.setMinimumWidth(0)
        tbl_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        tc_lay = QVBoxLayout(tbl_card)
        tc_lay.setContentsMargins(16, 14, 16, 14)
        tc_lay.setSpacing(10)

        t_bar = QHBoxLayout()
        t_bar.setSpacing(6)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self.btn_tab_all = QPushButton("All activities (0)")
        self.btn_tab_first = QPushButton("First in case (0)")
        self.btn_tab_last = QPushButton("Last in case (0)")
        for idx, (btn, key) in enumerate(
            [
                (self.btn_tab_all, "all"),
                (self.btn_tab_first, "first"),
                (self.btn_tab_last, "last"),
            ]
        ):
            btn.setObjectName("metricPill")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            self._tab_group.addButton(btn, idx)
            btn.clicked.connect(lambda _c=False, k=key: self._set_table_filter(k))
            t_bar.addWidget(btn)

        t_bar.addStretch(1)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Search activities")
        self.txt_search.setFixedWidth(210)
        self.txt_search.textChanged.connect(self._apply_search)
        t_bar.addWidget(self.txt_search)
        tc_lay.addLayout(t_bar)

        self.model = _FluxStatsTableModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.proxy.setFilterKeyColumn(0)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

        self.table = style_disco_table(QTableView())
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setMinimumHeight(230)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.setItemDelegateForColumn(2, _RelFreqDelegate(self.table))
        self.table.setItemDelegateForColumn(5, _RangeBarDelegate(self.table))
        tc_lay.addWidget(self.table, 1)

        b_lay.addWidget(tbl_card, 1)
        d_lay.addWidget(self.body_widget, 1)
        self.body_widget.hide()

        scroll.setWidget(dash)

    # ------------------------------------------------------------------ API
    def set_event_data(self, event_df: pd.DataFrame | None) -> None:
        if event_df is not None:
            validate_event_dataframe(event_df, allow_empty=True)

        self.event_df = event_df
        self._bundle = None
        self._selected_attr = ACTIVITY_ATTRIBUTE
        self._clear_ui()

        if event_df is None or event_df.empty:
            self._dirty = False
            self.inline_loader.stop()
            self.empty_state.show()
            self.body_widget.hide()
            return

        self.empty_state.hide()
        self.body_widget.show()
        self._dirty = True
        if self.isVisible():
            self.refresh_statistics()

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        if self._dirty and self.event_df is not None and not self.event_df.empty:
            self.refresh_statistics()

    def refresh_statistics(self) -> None:
        if self.event_df is None or self.event_df.empty:
            return
        df_ref = self.event_df
        self._dirty = False
        self.inline_loader.start("Computing statistics…")
        GLOBAL_TASK_SCHEDULER.submit(
            "overview_statistics",
            lambda: _compute_statistics_bundle(df_ref),
            on_success=self._on_bundle_ready,
            on_error=self._on_bundle_error,
        )

    def refresh_theme(self) -> None:
        pal = get_theme_palette()
        self._lbl_attr_heading.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_dist_title.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_donut_title.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {pal['text']};"
        )
        self.attr_list.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; outline: none; }}"
            f"QListWidget::item {{ color: {pal['text_muted']}; padding: 8px 10px; "
            f"border-radius: 7px; margin: 1px 0; font-size: 12px; }}"
            f"QListWidget::item:hover {{ background: {pal['surface_hi']}; color: {pal['text']}; }}"
            f"QListWidget::item:selected {{ background: {pal['surface_hi']}; color: {pal['text']}; "
            f"font-weight: 700; border-left: 3px solid {pal['accent']}; }}"
        )
        for c in (self.card_total, self.card_max, self.card_mean, self.card_median):
            c.refresh_theme()
        self.empty_state.apply_theme()
        self.inline_loader.apply_theme()
        self.chart.update()
        self.donut.update()
        self.table.viewport().update()

    def export_current_table(self) -> None:
        rows = self.model.rows()
        if not rows:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Statistics Report to CSV",
            str(Path.home() / f"statistics_{self._selected_attr.replace(':', '_')}.csv"),
            "CSV Files (*.csv);;All Files (*.*)",
        )
        if not path:
            return
        try:
            export_rows_to_csv(
                [
                    {
                        "name": r["name"],
                        "frequency": r["freq"],
                        "relative_frequency": r["rel_str"],
                        "median_duration": r["median_str"],
                        "mean_duration": r["mean_str"],
                    }
                    for r in rows
                ],
                path,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    # ------------------------------------------------------------------ slots
    def _clear_ui(self) -> None:
        self.attr_list.clear()
        self.lbl_attr_footer.setText("0 attributes available")
        self.model.set_rows([])
        self.chart.set_series([], [], "Frequency")
        self.donut.set_donut("0", "resources", [])

    def _on_bundle_ready(self, bundle: dict[str, Any]) -> None:
        self.inline_loader.stop()
        if bundle.get("empty"):
            self.empty_state.show()
            self.body_widget.hide()
            return
        self._bundle = bundle
        self.empty_state.hide()
        self.body_widget.show()

        kpis = bundle["kpis"]
        self.lbl_analyzed.setText(
            f"● {kpis['cases']} cases · {kpis['events']} events"
        )

        # Populate attribute sidebar dynamically
        self.attr_list.blockSignals(True)
        self.attr_list.clear()
        attrs = bundle["attributes"]
        for info in attrs:
            item = QListWidgetItem(f"{info['label']}    ({info['count_badge']})")
            item.setData(Qt.ItemDataRole.UserRole, info["col"])
            self.attr_list.addItem(item)
        self.attr_list.blockSignals(False)
        self.lbl_attr_footer.setText(f"{len(attrs)} attributes available for analysis")

        # Populate Resource Donut
        donut = bundle["donut"]
        self.lbl_donut_eyebrow.setText(donut["eyebrow"])
        self.lbl_donut_title.setText(donut["title"])
        self.donut.set_donut(donut["center_value"], donut["center_unit"], donut["slices"])
        self._rebuild_donut_legend(donut["slices"])

        if self.attr_list.count() > 0:
            self.attr_list.setCurrentRow(0)
            self._render_selected_attribute()

    def _on_bundle_error(self, msg: str) -> None:
        self.inline_loader.stop()
        self.empty_state.set_state(
            "error",
            "Statistics Computation Failed",
            msg,
            "Retry",
        )
        self.empty_state.show()
        self.body_widget.hide()

    def _rebuild_donut_legend(self, slices: list[tuple[str, float]]) -> None:
        while self.legend_layout.count():
            item = self.legend_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        pal = get_theme_palette()
        colors = (
            ["#C2FF3D", "#55DB8A", "#E5E7EB", "#4B5563"]
            if pal["name"] == "dark"
            else ["#059669", "#34D399", "#3F3F46", "#CBD5E1"]
        )
        for idx, (label, pct) in enumerate(slices):
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {colors[idx % len(colors)]}; font-size: 9px;")
            lbl = QLabel(label)
            lbl.setStyleSheet(f"font-size: 11px; color: {pal['text_secondary']};")
            val = QLabel(f"{pct:.1f}%")
            val.setStyleSheet(
                f"font-family: Consolas, monospace; font-size: 11px; font-weight: 700; color: {pal['text']};"
            )
            rl.addWidget(dot)
            rl.addWidget(lbl, 1)
            rl.addWidget(val)
            self.legend_layout.addWidget(row_w)

    def _filter_attributes(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.attr_list.count()):
            item = self.attr_list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().lower())

    def _on_attr_selected(self, row: int) -> None:
        if row < 0 or self._bundle is None:
            return
        item = self.attr_list.item(row)
        self._selected_attr = str(item.data(Qt.ItemDataRole.UserRole) or ACTIVITY_ATTRIBUTE)
        self._table_filter = "all"
        self.btn_tab_all.setChecked(True)
        self._render_selected_attribute()

    def _set_metric_mode(self, mode: str) -> None:
        self._metric_mode = mode
        self._render_selected_attribute()

    def _set_table_filter(self, key: str) -> None:
        self._table_filter = key
        self._render_selected_attribute()

    def _apply_search(self, text: str) -> None:
        self.proxy.setFilterFixedString(text)

    def _render_selected_attribute(self) -> None:
        if self._bundle is None:
            return
        rows = self._bundle["attr_tables"].get(self._selected_attr, [])
        attr_label = _friendly_attr_label(self._selected_attr)

        # Update 4 KPI Bento Cards dynamically
        total_distinct = len(rows)
        max_freq = rows[0]["freq"] if rows else 0
        max_name = rows[0]["name"] if rows else "—"
        mean_freq = (sum(r["freq"] for r in rows) / total_distinct) if total_distinct else 0.0
        med_dur_str = self._bundle["kpis"]["median_dur"]

        self.card_total.set_data(
            f"TOTAL {attr_label.upper()}S" if not attr_label.endswith("y") else f"TOTAL {attr_label[:-1].upper()}IES",
            f"{total_distinct:,}",
            f"{self._bundle['kpis']['cases']} cases · {self._bundle['kpis']['events']} events",
            is_pill=True,
        )
        self.card_max.set_data("MAX FREQUENCY", f"{max_freq:,}", max_name)
        self.card_mean.set_data(
            "MEAN FREQUENCY",
            f"{mean_freq:,.1f}",
            f"Across all {attr_label.lower()} values",
        )
        self.card_median.set_data(
            "MEDIAN CASE DURATION",
            med_dur_str,
            f"Mean: {self._bundle['kpis']['mean_dur']}",
            is_pill=True,
        )

        # Update chart
        self.lbl_dist_eyebrow.setText(f"{attr_label.upper()} PERFORMANCE")
        self.lbl_dist_title.setText(f"{attr_label} Distribution")
        key_map = {
            "freq": ("freq", "Frequency"),
            "median": ("median_sec", "Median duration"),
            "mean": ("mean_sec", "Mean duration"),
            "sum": ("sum_sec", "Aggregate duration"),
        }
        val_key, metric_lbl = key_map.get(self._metric_mode, ("freq", "Frequency"))
        sorted_rows = sorted(rows, key=lambda r: float(r.get(val_key, 0.0)), reverse=True)
        self.chart.set_series(
            [r["name"] for r in sorted_rows[:10]],
            [float(r.get(val_key, 0.0)) for r in sorted_rows[:10]],
            metric_lbl,
        )

        # Update filter tabs & table
        first_cnt = sum(1 for r in rows if r.get("is_first"))
        last_cnt = sum(1 for r in rows if r.get("is_last"))
        is_act = self._selected_attr == ACTIVITY_ATTRIBUTE
        self.btn_tab_all.setText(f"All {attr_label.lower()} ({len(rows)})")
        self.btn_tab_first.setText(f"First in case ({first_cnt})")
        self.btn_tab_last.setText(f"Last in case ({last_cnt})")
        self.btn_tab_first.setVisible(is_act)
        self.btn_tab_last.setVisible(is_act)

        if is_act and self._table_filter == "first":
            display_rows = [r for r in rows if r.get("is_first")]
        elif is_act and self._table_filter == "last":
            display_rows = [r for r in rows if r.get("is_last")]
        else:
            display_rows = rows

        self.model.set_rows(display_rows, first_header=f"{attr_label} Name")


__all__ = ["OverviewPage", "calculate_case_durations", "_compute_statistics_bundle"]
