"""Entry point for Disco - Lite (by Kelompok 7) Process Mining Desktop App."""

from __future__ import annotations

import os
import sys


def _configure_low_end_cpu_guard() -> None:
    """Cap native BLAS/OpenMP thread pools before importing NumPy/SciPy/PM4Py.

    Prevents 100% all-core saturation and UI freezes on mainstream 4-core
    laptops (e.g. Intel Core i5 Gen 10 with 8 GB RAM).
    """
    logical_cores = os.cpu_count() or 2
    safe_threads = str(max(1, min(2, logical_cores // 2)))
    for env_var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ.setdefault(env_var, safe_threads)


_configure_low_end_cpu_guard()

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.main_window import MainWindow, QSS  # noqa: E402


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)

    window = MainWindow()
    window.dataset_requested.connect(window.load_data_file)

    if "--demo" in sys.argv:
        window._load_sample_log()

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
