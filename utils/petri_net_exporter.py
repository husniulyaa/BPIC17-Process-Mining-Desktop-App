"""PNG & SVG exporter for PySide6 QGraphicsScene Petri net diagrams.

Renders the entire Petri net scene bounding rectangle (not merely the visible
viewport) at high DPI for PNG and true scalable vector graphics for SVG via
``PySide6.QtSvg.QSvgGenerator`` — requiring zero external Graphviz binaries.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import QGraphicsScene

MAX_PNG_DIMENSION = 8192


def _resolve_output_path(output_path: str | Path, required_suffix: str) -> Path:
    if not output_path or not str(output_path).strip():
        raise ValueError("Output file path must not be empty.")
    path = Path(output_path)
    if path.exists() and path.is_dir():
        raise ValueError(f"Output path is a directory, not a file: {path}")
    if path.suffix.lower() != required_suffix.lower():
        path = path.with_suffix(required_suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _scene_source_rect(scene: QGraphicsScene, margin: float) -> QRectF:
    if scene is None:
        raise ValueError("Cannot export: Petri net scene is None.")
    bounds = scene.itemsBoundingRect()
    if bounds.isNull() or bounds.width() <= 0 or bounds.height() <= 0:
        raise ValueError("Cannot export an empty Petri net diagram.")
    pad = max(0.0, float(margin))
    return bounds.adjusted(-pad, -pad, pad, pad)


def export_scene_to_png(
    scene: QGraphicsScene,
    output_path: str | Path,
    *,
    scale: float = 2.0,
    margin: float = 32.0,
    background: str = "#FFFFFF",
) -> Path:
    """Export the full ``QGraphicsScene`` Petri net diagram to a crisp PNG file."""
    target_path = _resolve_output_path(output_path, ".png")
    source_rect = _scene_source_rect(scene, margin)

    eff_scale = max(0.5, float(scale))
    raw_w = source_rect.width() * eff_scale
    raw_h = source_rect.height() * eff_scale
    longest = max(raw_w, raw_h)
    if longest > MAX_PNG_DIMENSION:
        eff_scale *= MAX_PNG_DIMENSION / longest

    img_w = max(64, int(round(source_rect.width() * eff_scale)))
    img_h = max(64, int(round(source_rect.height() * eff_scale)))

    image = QImage(img_w, img_h, QImage.Format.Format_ARGB32)
    image.fill(QColor(background))

    painter = QPainter(image)
    try:
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        target_rect = QRectF(0.0, 0.0, float(img_w), float(img_h))
        scene.render(painter, target_rect, source_rect)
    finally:
        painter.end()

    if not image.save(str(target_path), "PNG"):
        raise OSError(f"Failed to save PNG visualization to '{target_path}'.")
    return target_path


def export_scene_to_svg(
    scene: QGraphicsScene,
    output_path: str | Path,
    *,
    margin: float = 32.0,
    background: str = "#FFFFFF",
    title: str = "Disco - Lite Petri Net Visualization",
    description: str = "Exported from Disco - Lite (Kelompok 7)",
) -> Path:
    """Export the full ``QGraphicsScene`` Petri net diagram to a vector SVG file."""
    target_path = _resolve_output_path(output_path, ".svg")
    source_rect = _scene_source_rect(scene, margin)

    svg_w = max(64, int(round(source_rect.width())))
    svg_h = max(64, int(round(source_rect.height())))

    generator = QSvgGenerator()
    generator.setFileName(str(target_path))
    generator.setSize(QSize(svg_w, svg_h))
    generator.setViewBox(QRectF(0.0, 0.0, float(svg_w), float(svg_h)))
    generator.setTitle(title)
    generator.setDescription(description)

    painter = QPainter(generator)
    try:
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        target_rect = QRectF(0.0, 0.0, float(svg_w), float(svg_h))
        painter.fillRect(target_rect, QColor(background))
        scene.render(painter, target_rect, source_rect)
    finally:
        painter.end()

    if not target_path.is_file() or target_path.stat().st_size == 0:
        raise OSError(f"Failed to save SVG visualization to '{target_path}'.")
    return target_path


__all__ = ["export_scene_to_png", "export_scene_to_svg"]
