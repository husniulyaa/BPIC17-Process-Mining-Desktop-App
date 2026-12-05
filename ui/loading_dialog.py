"""FluxMine modal loading dialog powered by the reusable ``ProcessProgress`` component."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget

from ui.flux_components import ProcessProgress, get_theme_palette


class DiscoLoadingDialog(QDialog):
    """Centered FluxMine modal progress dialog shown during file import & column mapping."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint,
        )
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("FluxMine · Processing")
        self.setFixedSize(440, 152)

        self._start_ts = 0.0
        self._base_stage = "Preparing reader…"
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._on_tick)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.progress_card = ProcessProgress(
            title="Importing Event Data…",
            subtitle=self._base_stage,
            progress=None,
            cancellable=False,
            parent=self,
        )
        outer.addWidget(self.progress_card)

        # Compatibility attributes for callers/tests
        self.lbl_title = self.progress_card.lbl_title
        self.lbl_stage = self.progress_card.lbl_subtitle

    def start(
        self,
        title: str = "Importing Event Data…",
        stage: str = "Preparing…",
        progress: float | None = None,
    ) -> None:
        self._start_ts = time.perf_counter()
        self._base_stage = stage
        self.progress_card.apply_theme()
        self.progress_card.set_content(title, stage, progress)
        if not self._timer.isActive():
            self._timer.start()
        self._center_over_parent()
        self.show()
        self.raise_()

    def update_stage(self, stage: str, progress: float | None = None) -> None:
        self._base_stage = stage
        elapsed = max(0, int(time.perf_counter() - self._start_ts)) if self._start_ts else 0
        mm, ss = divmod(elapsed, 60)
        self.progress_card.set_content(
            subtitle=f"{stage}  ·  {mm:02d}:{ss:02d}",
            progress=progress,
        )

    def finish(self) -> None:
        self._timer.stop()
        self.progress_card.stop()
        self.hide()

    def _on_tick(self) -> None:
        elapsed = max(0, int(time.perf_counter() - self._start_ts))
        mm, ss = divmod(elapsed, 60)
        pal = get_theme_palette()
        self.progress_card.lbl_engine.setText(
            f"Processing in Python engine… ({mm:02d}:{ss:02d})"
        )
        self.progress_card.lbl_engine.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {pal['text_muted']};"
        )

    def _center_over_parent(self) -> None:
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            geo = parent.frameGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )


__all__ = ["DiscoLoadingDialog"]
