"""Shared FluxMine-styled PySide6 widgets (preserving all Disco-Lite contracts).

Adapts dynamically to FluxMine Dark (default obsidian ``#0C0D0E`` + electric
lime ``#C2FF3D`` & emerald ``#55DB8A``) and Light themes via
``ui.flux_components.get_theme_palette()``.
"""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import QModelIndex, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ui.flux_components import build_flux_qss, get_theme_palette

DISCO_COLORS = {
    "chrome_top": "#111213",
    "chrome_bot": "#0C0D0E",
    "chrome_border": "#26292D",
    "subbar_bg": "#111213",
    "subbar_border": "#26292D",
    "workspace_bg": "#0C0D0E",
    "panel_bg": "#16181A",
    "panel_alt": "#181A1C",
    "border": "#26292D",
    "border_strong": "#33373C",
    "text": "#F4F5F5",
    "text_muted": "#8E9299",
    "text_light": "#646970",
    "blue": "#C2FF3D",
    "blue_hi": "#CEFF63",
    "blue_dark": "#55DB8A",
    "blue_bar": "#55DB8A",
    "blue_soft": "#253018",
    "chart_top": "#16181A",
    "chart_bot": "#0E1012",
    "chart_border": "#26292D",
    "chart_fill": "#338A65",
    "chart_stroke": "#C2FF3D",
    "footer_top": "#101112",
    "footer_bot": "#101112",
    "footer_border": "#26292D",
    "warn_bg": "#2C2312",
    "warn_border": "#FBBF24",
    "warn_text": "#FDE68A",
    "cancel_bg": "#2B1719",
    "cancel_border": "#F87171",
    "accept_bg": "#162A20",
    "accept_border": "#55DB8A",
    "fraud_bg": "#2C2312",
    "fraud_border": "#FBBF24",
}

DISCO_QSS = build_flux_qss("dark")


def make_disco_search(placeholder: str = "Search...") -> QLineEdit:
    edit = QLineEdit()
    edit.setObjectName("discoSearch")
    edit.setPlaceholderText(placeholder)
    edit.setClearButtonEnabled(True)
    edit.setMinimumWidth(180)
    return edit


def style_disco_table(table: QTableView) -> QTableView:
    """Apply consistent FluxMine table settings."""
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(28)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setHighlightSections(False)
    table.setShowGrid(True)
    return table


class DiscoBarDelegate(QStyledItemDelegate):
    """Paints an inline proportional FluxMine lime-emerald bar inside numeric cells."""

    def __init__(
        self,
        max_provider: Any = None,
        bar_color: str = "#55DB8A",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._max_provider = max_provider
        self._bar_color = QColor(bar_color)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        raw_val = index.data(Qt.ItemDataRole.UserRole)
        max_val = 0.0
        if callable(self._max_provider):
            try:
                max_val = float(self._max_provider(index.column()) or 0.0)
            except Exception:
                max_val = 0.0

        is_selected = bool(option.state & option.state.State_Selected)
        super().paint(painter, option, index)

        if raw_val is None or max_val <= 0:
            return
        try:
            numeric = float(raw_val)
        except (TypeError, ValueError):
            return
        if numeric <= 0:
            return

        pal = get_theme_palette()
        ratio = min(1.0, max(0.0, numeric / max_val))
        bar_area_width = min(74, max(28, int(option.rect.width() * 0.38)))
        bar_w = max(3, int(bar_area_width * ratio))
        bar_h = 6
        bar_x = option.rect.right() - bar_area_width - 8
        bar_y = option.rect.top() + (option.rect.height() - bar_h) // 2

        if bar_x <= option.rect.left() + 40:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track_color = QColor(pal["border"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_area_width, bar_h), 3.0, 3.0)

        bar_grad = QLinearGradient(bar_x, bar_y, bar_x + bar_area_width, bar_y)
        if is_selected:
            bar_grad.setColorAt(0.0, QColor(pal["accent"]))
            bar_grad.setColorAt(1.0, QColor(pal["emerald"]))
        else:
            bar_grad.setColorAt(0.0, QColor("#338A65"))
            bar_grad.setColorAt(1.0, QColor("#C2FF3D") if pal["name"] == "dark" else QColor("#10B981"))
        painter.setBrush(bar_grad)
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 3.0, 3.0)
        painter.restore()


class _SidebarItemDelegate(QStyledItemDelegate):
    """Renders two-line FluxMine master-list items with lime accent selection."""

    ROLE_TITLE = Qt.ItemDataRole.UserRole + 1
    ROLE_SUBTITLE = Qt.ItemDataRole.UserRole + 2
    ROLE_KEY = Qt.ItemDataRole.UserRole + 3

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> QSize:
        return QSize(185, 48)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        rect = option.rect
        is_selected = bool(option.state & option.state.State_Selected)
        is_hover = bool(option.state & option.state.State_MouseOver)

        painter.fillRect(rect, QColor(pal["surface"]))
        card_rect = QRectF(rect.adjusted(6, 3, -6, -3))

        if is_selected:
            painter.setPen(QPen(QColor(pal["accent"]), 1.2))
            painter.setBrush(QColor(pal["accent_soft"]))
            painter.drawRoundedRect(card_rect, 8.0, 8.0)
        elif is_hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal["surface_hi"]))
            painter.drawRoundedRect(card_rect, 8.0, 8.0)

        title = str(index.data(self.ROLE_TITLE) or "")
        subtitle = str(index.data(self.ROLE_SUBTITLE) or "")

        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSize(9)
        painter.setFont(title_font)
        painter.setPen(
            QColor(pal["accent"] if pal["name"] == "dark" else "#065F46")
            if is_selected
            else QColor(pal["text"])
        )

        text_left = rect.left() + 14
        text_width = max(40, rect.width() - 34)
        fm_title = QFontMetrics(title_font)
        painter.drawText(
            QRect(text_left, rect.top() + 7, text_width, 18),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            fm_title.elidedText(title, Qt.TextElideMode.ElideRight, text_width),
        )

        sub_font = QFont(option.font)
        sub_font.setPointSize(8)
        painter.setFont(sub_font)
        painter.setPen(QColor(pal["text_secondary"] if is_selected else pal["text_muted"]))
        fm_sub = QFontMetrics(sub_font)
        painter.drawText(
            QRect(text_left, rect.top() + 25, text_width, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            fm_sub.elidedText(subtitle, Qt.TextElideMode.ElideRight, text_width),
        )

        chev_font = QFont(option.font)
        chev_font.setBold(True)
        chev_font.setPointSize(11)
        painter.setFont(chev_font)
        painter.setPen(QColor(pal["accent"]) if is_selected else QColor(pal["text_subtle"]))
        painter.drawText(
            QRect(rect.right() - 22, rect.top(), 14, rect.height()),
            int(Qt.AlignmentFlag.AlignCenter),
            "›",
        )
        painter.restore()


class DiscoSidebarList(QWidget):
    """Titled FluxMine master-detail list (Views / Variants / Cases / Cohorts)."""

    item_selected = Signal(str)

    def __init__(self, header_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header_label = QLabel(header_text.upper())
        self.header_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.header_label.setStyleSheet(
            "padding: 8px 12px; font-size: 10px; font-weight: 700; "
            "letter-spacing: 0.8px; color: #8E9299;"
        )
        layout.addWidget(self.header_label)

        self.list_widget = QListWidget()
        self.list_widget.setItemDelegate(_SidebarItemDelegate(self.list_widget))
        self.list_widget.setMouseTracking(True)
        self.list_widget.currentItemChanged.connect(self._on_current_changed)
        layout.addWidget(self.list_widget, 1)

    def set_header(self, text: str) -> None:
        self.header_label.setText(text.upper())

    def set_items(
        self,
        items: Sequence[tuple[str, str, str]],
        *,
        select_key: str | None = None,
    ) -> None:
        self.list_widget.blockSignals(True)
        try:
            self.list_widget.clear()
            selected_row = 0
            for idx, (key, title, subtitle) in enumerate(items):
                item = QListWidgetItem()
                item.setData(_SidebarItemDelegate.ROLE_KEY, key)
                item.setData(_SidebarItemDelegate.ROLE_TITLE, title)
                item.setData(_SidebarItemDelegate.ROLE_SUBTITLE, subtitle)
                self.list_widget.addItem(item)
                if select_key is not None and key == select_key:
                    selected_row = idx
            if items:
                self.list_widget.setCurrentRow(selected_row)
        finally:
            self.list_widget.blockSignals(False)

        if items:
            current = self.list_widget.currentItem()
            if current is not None:
                self.item_selected.emit(
                    str(current.data(_SidebarItemDelegate.ROLE_KEY))
                )

    def select_key(self, key: str, *, emit_signal: bool = False) -> bool:
        target = str(key)
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            if item and str(item.data(_SidebarItemDelegate.ROLE_KEY)) == target:
                if not emit_signal:
                    self.list_widget.blockSignals(True)
                try:
                    self.list_widget.setCurrentRow(row)
                    self.list_widget.scrollToItem(item)
                finally:
                    if not emit_signal:
                        self.list_widget.blockSignals(False)
                return True
        return False

    def current_key(self) -> str | None:
        item = self.list_widget.currentItem()
        if item is None:
            return None
        return str(item.data(_SidebarItemDelegate.ROLE_KEY))

    def _on_current_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is not None:
            self.item_selected.emit(
                str(current.data(_SidebarItemDelegate.ROLE_KEY))
            )


class DiscoSegmentedToggle(QWidget):
    """FluxMine segmented pill toggle (e.g., Frequency | Performance, Graph | Table)."""

    changed = Signal(str)

    def __init__(
        self,
        options: Sequence[tuple[str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        self._keys: list[str] = []

        total = len(options)
        for idx, (key, caption) in enumerate(options):
            btn = QPushButton(caption)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if total == 1:
                btn.setObjectName("toolbarBtn")
            elif idx == 0:
                btn.setObjectName("segLeft")
            elif idx == total - 1:
                btn.setObjectName("segRight")
            else:
                btn.setObjectName("segMid")
            if idx == 0:
                btn.setChecked(True)
            self._group.addButton(btn, idx)
            self._buttons[key] = btn
            self._keys.append(key)
            layout.addWidget(btn)

        self._group.idClicked.connect(self._on_clicked)

    def set_label(self, key: str, text: str) -> None:
        if key in self._buttons:
            self._buttons[key].setText(text)

    def set_current(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def current_key(self) -> str:
        checked_id = self._group.checkedId()
        if 0 <= checked_id < len(self._keys):
            return self._keys[checked_id]
        return self._keys[0] if self._keys else ""

    def _on_clicked(self, idx: int) -> None:
        if 0 <= idx < len(self._keys):
            self.changed.emit(self._keys[idx])


class DiscoKpiPanel(QWidget):
    """Right-side metric summary list adapted to FluxMine Dark/Light themes."""

    def __init__(
        self,
        metrics: Sequence[tuple[str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setMinimumWidth(235)
        self.setMaximumWidth(340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 2, 4, 2)
        layout.setSpacing(6)

        self._value_labels: dict[str, QLabel] = {}
        self._caption_labels: list[QLabel] = []
        for key, caption in metrics:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)

            lbl_cap = QLabel(caption)
            lbl_cap.setStyleSheet("color: #8E9299; font-size: 11px;")
            self._caption_labels.append(lbl_cap)

            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #26292D; background: #26292D; max-height: 1px;")
            line.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )

            lbl_val = QLabel("—")
            lbl_val.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            lbl_val.setStyleSheet("font-size: 13px; font-weight: 700;")

            row.addWidget(lbl_cap)
            row.addWidget(line, 1)
            row.addWidget(lbl_val)

            wrapper = QWidget()
            wrapper.setLayout(row)
            layout.addWidget(wrapper)
            self._value_labels[key] = lbl_val

        layout.addStretch(1)

    def set_value(self, key: str, value: str) -> None:
        if key in self._value_labels:
            self._value_labels[key].setText(value)

    def set_values(self, values: dict[str, str]) -> None:
        for k, v in values.items():
            self.set_value(k, v)

    def reset(self) -> None:
        for lbl in self._value_labels.values():
            lbl.setText("—")


class DiscoDarkChart(QWidget):
    """FluxMine Bento chart canvas with emerald-to-lime gradient bars & area curves."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(145)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._values: list[float] = []
        self._labels: list[str] = []
        self._kind: str = "bars"
        self._x_caption: str = ""
        self._y_caption: str = ""
        self._empty_text: str = "Load an event log to view distribution"

    def set_series(
        self,
        values: Sequence[float],
        labels: Sequence[str] | None = None,
        *,
        kind: str = "bars",
        x_caption: str = "",
        y_caption: str = "",
        empty_text: str | None = None,
    ) -> None:
        self._values = [max(0.0, float(v)) for v in values]
        self._labels = [str(x) for x in labels] if labels is not None else []
        self._kind = kind
        self._x_caption = x_caption
        self._y_caption = y_caption
        if empty_text is not None:
            self._empty_text = empty_text
        self.update()

    def clear_chart(self, empty_text: str | None = None) -> None:
        self._values = []
        self._labels = []
        if empty_text is not None:
            self._empty_text = empty_text
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"

        outer = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        bg_grad = QLinearGradient(outer.topLeft(), outer.bottomLeft())
        if is_dark:
            bg_grad.setColorAt(0.0, QColor("#141618"))
            bg_grad.setColorAt(1.0, QColor("#0C0D0E"))
        else:
            bg_grad.setColorAt(0.0, QColor("#FFFFFF"))
            bg_grad.setColorAt(1.0, QColor("#F4F6F9"))

        painter.setPen(QPen(QColor(pal["border"]), 1.1))
        painter.setBrush(QBrush(bg_grad))
        painter.drawRoundedRect(outer, 10.0, 10.0)

        if not self._values or max(self._values, default=0.0) <= 0:
            painter.setPen(QColor(pal["text_muted"]))
            font = painter.font()
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(outer, int(Qt.AlignmentFlag.AlignCenter), self._empty_text)
            return

        left_pad = 32.0 if self._y_caption else 18.0
        right_pad = 16.0
        top_pad = 16.0
        bot_pad = 26.0
        plot = QRectF(
            outer.left() + left_pad,
            outer.top() + top_pad,
            max(20.0, outer.width() - left_pad - right_pad),
            max(20.0, outer.height() - top_pad - bot_pad),
        )

        # Horizontal gridlines
        grid_color = QColor(255, 255, 255, 16) if is_dark else QColor(0, 0, 0, 18)
        painter.setPen(QPen(grid_color, 1.0))
        for step in range(1, 4):
            gy = plot.top() + plot.height() * step / 4.0
            painter.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))

        painter.setPen(QPen(QColor(pal["border_strong"]), 1.0))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())

        max_v = max(self._values) or 1.0
        n = len(self._values)

        if self._kind == "area" and n >= 2:
            path = QPainterPath()
            line_path = QPainterPath()
            path.moveTo(plot.left(), plot.bottom())
            for i, val in enumerate(self._values):
                px = plot.left() + plot.width() * i / (n - 1)
                py = plot.bottom() - (val / max_v) * (plot.height() - 4.0)
                if i == 0:
                    line_path.moveTo(px, py)
                else:
                    line_path.lineTo(px, py)
                path.lineTo(px, py)
            path.lineTo(plot.right(), plot.bottom())
            path.closeSubpath()

            area_grad = QLinearGradient(plot.topLeft(), plot.bottomLeft())
            area_grad.setColorAt(0.0, QColor(63, 202, 130, 150))
            area_grad.setColorAt(1.0, QColor(26, 104, 74, 15))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(area_grad)
            painter.drawPath(path)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#C2FF3D" if is_dark else "#059669"), 2.0))
            painter.drawPath(line_path)
        else:
            slot_w = plot.width() / max(1, n)
            bar_w = max(3.0, min(28.0, slot_w * 0.72))
            painter.setPen(Qt.PenStyle.NoPen)
            for i, val in enumerate(self._values):
                bh = (val / max_v) * (plot.height() - 2.0)
                if bh <= 0.5 and val > 0:
                    bh = 2.0
                bx = plot.left() + i * slot_w + (slot_w - bar_w) / 2.0
                by = plot.bottom() - bh
                bar_grad = QLinearGradient(bx, by, bx, plot.bottom())
                if is_dark:
                    bar_grad.setColorAt(0.0, QColor("#C2FF3D"))
                    bar_grad.setColorAt(1.0, QColor("#338A65"))
                else:
                    bar_grad.setColorAt(0.0, QColor("#10B981"))
                    bar_grad.setColorAt(1.0, QColor("#047857"))
                painter.setBrush(bar_grad)
                painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), 3.0, 3.0)

        cap_font = painter.font()
        cap_font.setPointSize(8)
        painter.setFont(cap_font)
        painter.setPen(QColor(pal["text_muted"]))

        if self._labels:
            first_lbl = self._labels[0]
            last_lbl = self._labels[-1] if len(self._labels) > 1 else ""
            painter.drawText(
                QRectF(plot.left(), plot.bottom() + 4, 140, 18),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                first_lbl,
            )
            if last_lbl:
                painter.drawText(
                    QRectF(plot.right() - 140, plot.bottom() + 4, 140, 18),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    last_lbl,
                )

        if self._x_caption:
            painter.drawText(
                QRectF(plot.left(), plot.bottom() + 4, plot.width(), 18),
                int(Qt.AlignmentFlag.AlignCenter),
                self._x_caption,
            )

        if self._y_caption:
            painter.save()
            painter.translate(outer.left() + 13, plot.center().y())
            painter.rotate(-90)
            painter.drawText(
                QRectF(-plot.height() / 2.0, -8, plot.height(), 16),
                int(Qt.AlignmentFlag.AlignCenter),
                self._y_caption,
            )
            painter.restore()


class _TraceGraphCanvas(QWidget):
    """FluxMine vertical step-by-step case trace flow canvas."""

    step_clicked = Signal(int)

    CARD_W = 410.0
    CARD_H = 64.0
    GAP_H = 44.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._events: list[dict[str, Any]] = []
        self._selected_idx: int = -1
        self._highlights: set[str] = set()
        self._card_rects: list[QRectF] = []
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_events(
        self,
        events: Sequence[dict[str, Any]],
        *,
        highlight_activities: Sequence[str] | None = None,
    ) -> None:
        self._events = list(events)
        self._selected_idx = 0 if self._events else -1
        self._highlights = {
            str(a).strip() for a in (highlight_activities or []) if str(a).strip()
        }
        total_h = (
            int(28 + len(self._events) * (self.CARD_H + self.GAP_H))
            if self._events
            else 180
        )
        self.setMinimumHeight(max(180, total_h))
        self.setMinimumWidth(490)
        self.update()

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        pos = event.position()
        for idx, rect in enumerate(self._card_rects):
            if rect.contains(pos):
                self._selected_idx = idx
                self.update()
                self.step_clicked.emit(idx)
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"
        painter.fillRect(self.rect(), QColor(pal["canvas"]))

        self._card_rects = []
        if not self._events:
            painter.setPen(QColor(pal["text_muted"]))
            painter.drawText(
                self.rect(),
                int(Qt.AlignmentFlag.AlignCenter),
                "Select a case on the left to inspect its step-by-step process flow.",
            )
            return

        cx = max(self.CARD_W / 2.0 + 38.0, self.width() / 2.0)
        y = 18.0

        for idx, ev in enumerate(self._events):
            card_rect = QRectF(cx - self.CARD_W / 2.0, y, self.CARD_W, self.CARD_H)
            self._card_rects.append(card_rect)

            activity = str(ev.get("activity", ""))
            is_selected = idx == self._selected_idx

            if activity == "O_Cancelled":
                bg_c = pal["danger_soft"]
                border_c = pal["danger"]
                dot_c = pal["danger"]
            elif activity == "O_Accepted":
                bg_c = pal["emerald_soft"]
                border_c = pal["emerald"]
                dot_c = pal["emerald"]
            elif activity in self._highlights or "Fraud" in activity:
                bg_c = pal["warning_soft"]
                border_c = pal["warning"]
                dot_c = pal["warning"]
            else:
                bg_c = pal["surface"]
                border_c = pal["border_strong"]
                dot_c = pal["accent"]

            if is_selected:
                border_c = pal["accent"]

            # Step number pill
            badge_rect = QRectF(card_rect.left() - 30.0, y + 19.0, 24.0, 24.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal["accent"] if is_selected else pal["surface_hi"]))
            painter.drawRoundedRect(badge_rect, 7.0, 7.0)

            step_font = QFont(painter.font())
            step_font.setBold(True)
            step_font.setPointSize(8)
            painter.setFont(step_font)
            painter.setPen(QColor("#0C0D0E") if (is_selected and is_dark) else QColor(pal["text_secondary"]))
            painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), str(ev.get("step", idx + 1)))

            # Card body
            painter.setPen(QPen(QColor(border_c), 1.8 if is_selected else 1.1))
            painter.setBrush(QColor(bg_c))
            painter.drawRoundedRect(card_rect, 10.0, 10.0)

            # Status dot inside left
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(dot_c))
            painter.drawEllipse(QPointF(card_rect.left() + 16.0, y + 20.0), 4.0, 4.0)

            # Activity title
            act_font = QFont(painter.font())
            act_font.setBold(True)
            act_font.setPointSize(10)
            painter.setFont(act_font)
            painter.setPen(QColor(pal["text"]))
            fm_act = QFontMetrics(act_font)
            painter.drawText(
                QRectF(card_rect.left() + 28, y + 8, card_rect.width() - 40, 20),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                fm_act.elidedText(activity, Qt.TextElideMode.ElideRight, int(card_rect.width() - 40)),
            )

            # Meta line 1
            meta_font = QFont(painter.font())
            meta_font.setBold(False)
            meta_font.setPointSize(8)
            painter.setFont(meta_font)
            painter.setPen(QColor(pal["text_muted"]))

            start_ts_txt = ev.get("start_timestamp")
            ts_text = str(start_ts_txt or ev.get("timestamp") or "timestamp unavailable")[:19].replace("T", " ")
            res_val = ev.get("resource") or ev.get("org:resource")
            prefix = "started " if start_ts_txt else ""
            line1 = f"{prefix}{ts_text}" + (f"  ·  {res_val}" if res_val else "")
            painter.drawText(
                QRectF(card_rect.left() + 28, y + 29, card_rect.width() - 40, 15),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                line1,
            )

            # Meta line 2
            svc_secs = ev.get("service_time_seconds")
            svc_disp = ev.get("service_time_display")
            lc_val = ev.get("lifecycle") or ev.get("lifecycle:transition")
            role_val = ev.get("role")
            line2_parts = []
            if svc_secs is not None and svc_secs > 0:
                line2_parts.append(f"service: {svc_disp}")
            elif start_ts_txt:
                line2_parts.append("instant")
            if lc_val:
                line2_parts.append(str(lc_val))
            if role_val and role_val != "intermediate":
                line2_parts.append(role_val.replace("_", " "))
            line2 = "  ·  ".join(line2_parts) if line2_parts else "completed"
            painter.setPen(QColor(pal["emerald"]))
            painter.drawText(
                QRectF(card_rect.left() + 28, y + 44, card_rect.width() - 40, 15),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                line2,
            )

            # Connector & wait pill
            if idx < len(self._events) - 1:
                next_ev = self._events[idx + 1]
                arrow_top = card_rect.bottom() + 2.0
                arrow_bot = card_rect.bottom() + self.GAP_H - 3.0

                painter.setPen(QPen(QColor(pal["border_strong"]), 2.0))
                painter.drawLine(QPointF(cx, arrow_top), QPointF(cx, arrow_bot - 5.0))

                head = QPolygonF(
                    [
                        QPointF(cx, arrow_bot),
                        QPointF(cx - 4.5, arrow_bot - 6.5),
                        QPointF(cx + 4.5, arrow_bot - 6.5),
                    ]
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(pal["border_strong"]))
                painter.drawPolygon(head)

                delta_txt = str(next_ev.get("delta_from_prev_display") or "")
                if delta_txt and delta_txt != "—":
                    mid_y = (arrow_top + arrow_bot) / 2.0
                    painter.setBrush(QColor(pal["surface_hi"]))
                    painter.setPen(QPen(QColor(pal["border_strong"]), 1.0))

                    pill_font = QFont(painter.font())
                    pill_font.setPointSize(8)
                    painter.setFont(pill_font)
                    fm_pill = QFontMetrics(pill_font)
                    pw = max(56.0, float(fm_pill.horizontalAdvance(delta_txt) + 18))
                    pill_rect = QRectF(cx + 10.0, mid_y - 10.0, pw, 20.0)
                    painter.drawRoundedRect(pill_rect, 9.0, 9.0)
                    painter.setPen(QColor(pal["text_secondary"]))
                    painter.drawText(pill_rect, int(Qt.AlignmentFlag.AlignCenter), delta_txt)

            y += self.CARD_H + self.GAP_H


class DiscoTraceGraphWidget(QScrollArea):
    """Scrollable FluxMine step-by-step case trace flow widget."""

    step_clicked = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self._canvas = _TraceGraphCanvas(self)
        self._canvas.step_clicked.connect(self.step_clicked.emit)
        self.setWidget(self._canvas)

    def set_events(
        self,
        events: Sequence[dict[str, Any]],
        *,
        highlight_activities: Sequence[str] | None = None,
    ) -> None:
        self._canvas.set_events(events, highlight_activities=highlight_activities)
        self.verticalScrollBar().setValue(0)


__all__ = [
    "DISCO_COLORS",
    "DISCO_QSS",
    "DiscoBarDelegate",
    "DiscoDarkChart",
    "DiscoKpiPanel",
    "DiscoSearchBox",
    "DiscoSegmentedToggle",
    "DiscoSidebarList",
    "DiscoTraceGraphWidget",
    "_SidebarItemDelegate",
    "make_disco_search",
    "style_disco_table",
]
DiscoSearchBox = make_disco_search
