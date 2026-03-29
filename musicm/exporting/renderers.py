from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
    QTransform,
)

from ..audio_tools import AudioAnalysis
from ..lyrics import current_lyric_state
from ..models import ProjectConfig
from .models import SequenceExportConfig


class SequenceFrameRenderer:
    def __init__(self, project: ProjectConfig, analysis: AudioAnalysis | None) -> None:
        self.project = project
        self.analysis = analysis
        self._cover_image = self._load_image(project.cover_path)
        self._vinyl_image = self._load_vinyl_image()

    def render_frame(self, config: SequenceExportConfig, position_ms: int) -> QImage:
        image = QImage(config.width, config.height, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)

        painter = QPainter(image)
        painter.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
            | QPainter.TextAntialiasing
        )
        rect = QRectF(0, 0, config.width, config.height)

        if config.export_type == "spectrum":
            self._draw_spectrum_export(painter, rect, config, position_ms)
        elif config.export_type == "disc":
            self._draw_disc_export(painter, rect, config, position_ms)
        elif config.export_type == "combo":
            self._draw_combo_export(painter, rect, config, position_ms)
        elif config.export_type == "lyrics":
            self._draw_lyrics_export(painter, rect, position_ms, show_panel=config.lyrics_show_panel)

        painter.end()
        return image

    def _load_image(self, raw_path: str) -> QImage | None:
        if not raw_path:
            return None
        path = Path(raw_path)
        if not path.exists():
            return None
        image = QImage(str(path))
        return image if not image.isNull() else None

    def _load_vinyl_image(self) -> QImage | None:
        image_dir = Path.cwd() / "resource" / "image"
        candidates = [
            image_dir / "黑胶唱片_500.png",
            *sorted(image_dir.glob("*黑胶*.png")),
            *sorted(image_dir.glob("*.png")),
        ]
        for path in candidates:
            if not path.exists():
                continue
            image = QImage(str(path))
            if not image.isNull():
                return image
        return None

    def _bands_at(self, position_ms: int) -> np.ndarray:
        if not self.analysis:
            return np.zeros(72, dtype=np.float32)
        return self.analysis.bands_at(position_ms)

    def _rotation_degrees(self, position_ms: int) -> float:
        return position_ms * 0.018

    def _record_transform(self, center: QPointF, size: float, rotation_deg: float) -> QTransform:
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(-17.0, Qt.YAxis, 920.0)
        transform.rotate(rotation_deg)
        transform.translate(-size / 2.0, -size / 2.0)
        return transform

    def _flat_disc_transform(self, center: QPointF, size: float, rotation_deg: float) -> QTransform:
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(rotation_deg)
        transform.translate(-size / 2.0, -size / 2.0)
        return transform

    def _disc_image(self, size: int) -> QImage:
        target = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        target.fill(Qt.transparent)

        painter = QPainter(target)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        disc_path = QPainterPath()
        disc_path.addEllipse(QRectF(0, 0, size, size))
        painter.setClipPath(disc_path)

        if self._vinyl_image:
            source = self._vinyl_image
            side = min(source.width(), source.height())
            source_rect = QRectF(
                (source.width() - side) / 2.0,
                (source.height() - side) / 2.0,
                side,
                side,
            )
            painter.drawImage(QRectF(0, 0, size, size), source, source_rect)
        else:
            base = QRadialGradient(QPointF(size * 0.44, size * 0.36), size * 0.72)
            base.setColorAt(0.0, QColor("#3c4047"))
            base.setColorAt(0.45, QColor("#14171b"))
            base.setColorAt(1.0, QColor("#050608"))
            painter.fillRect(QRectF(0, 0, size, size), base)

        painter.setPen(QPen(QColor(255, 255, 255, 16), 1))
        painter.setBrush(Qt.NoBrush)
        for ratio in (0.70, 0.76, 0.82, 0.88, 0.94):
            radius = size * ratio / 2.0
            painter.drawEllipse(QPointF(size / 2.0, size / 2.0), radius, radius)

        painter.setClipping(False)
        label_rect = QRectF(size * 0.24, size * 0.24, size * 0.52, size * 0.52)
        label_path = QPainterPath()
        label_path.addEllipse(label_rect)
        painter.setClipPath(label_path)

        if self._cover_image:
            source = self._cover_image
            side = min(source.width(), source.height())
            source_rect = QRectF(
                (source.width() - side) / 2.0,
                (source.height() - side) / 2.0,
                side,
                side,
            )
            painter.drawImage(label_rect, source, source_rect)
        else:
            fallback = QLinearGradient(label_rect.topLeft(), label_rect.bottomRight())
            fallback.setColorAt(0.0, QColor("#f0a86e"))
            fallback.setColorAt(0.55, QColor("#dc6f67"))
            fallback.setColorAt(1.0, QColor("#5b3a48"))
            painter.fillRect(label_rect, fallback)

        painter.setClipping(False)
        painter.setClipPath(disc_path)
        painter.setPen(QPen(QColor(255, 240, 220, 38), max(1.0, size * 0.008)))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(label_rect)

        shade = QRadialGradient(QPointF(size * 0.36, size * 0.28), size * 0.84)
        shade.setColorAt(0.0, QColor(255, 255, 255, 92))
        shade.setColorAt(0.38, QColor(255, 255, 255, 14))
        shade.setColorAt(0.72, QColor(0, 0, 0, 26))
        shade.setColorAt(1.0, QColor(0, 0, 0, 115))
        painter.fillRect(QRectF(0, 0, size, size), shade)
        painter.setClipping(False)

        center_rect = QRectF(size * 0.463, size * 0.463, size * 0.074, size * 0.074)
        center_grad = QRadialGradient(center_rect.center(), center_rect.width() * 0.52)
        center_grad.setColorAt(0.0, QColor("#d7d6d2"))
        center_grad.setColorAt(0.5, QColor("#7e7d78"))
        center_grad.setColorAt(1.0, QColor("#1c1d20"))
        painter.setBrush(center_grad)
        painter.setPen(QPen(QColor(255, 255, 255, 55), 1.2))
        painter.drawEllipse(center_rect)
        painter.end()
        return target

    def _draw_disc_export(
        self,
        painter: QPainter,
        rect: QRectF,
        config: SequenceExportConfig,
        position_ms: int,
    ) -> None:
        center = rect.center()
        size = float(min(config.disc_size, int(min(rect.width(), rect.height()) * 0.88)))
        self._draw_disc(painter, center, size, config.disc_style, position_ms, with_shadow=True)

    def _draw_combo_export(
        self,
        painter: QPainter,
        rect: QRectF,
        config: SequenceExportConfig,
        position_ms: int,
    ) -> None:
        center = rect.center()
        size = float(min(config.disc_size, int(min(rect.width(), rect.height()) * 0.72)))
        self._draw_disc(painter, center, size, config.disc_style, position_ms, with_shadow=True)
        self._draw_spectrum(
            painter,
            rect,
            config,
            position_ms,
            center_override=center,
            disc_size=size,
            perspective=(config.disc_style == "perspective"),
        )

    def _draw_disc(
        self,
        painter: QPainter,
        center: QPointF,
        size: float,
        disc_style: str,
        position_ms: int,
        *,
        with_shadow: bool,
    ) -> None:
        painter.save()
        if with_shadow:
            shadow_rect = QRectF(
                center.x() - size * 0.48,
                center.y() + size * (0.28 if disc_style == "perspective" else 0.34),
                size * 0.96,
                size * 0.18,
            )
            shadow_gradient = QRadialGradient(shadow_rect.center(), shadow_rect.width() * 0.65)
            shadow_gradient.setColorAt(0.0, QColor(0, 0, 0, 120))
            shadow_gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(shadow_gradient)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(shadow_rect)

        rotation_deg = self._rotation_degrees(position_ms)
        transform = (
            self._record_transform(center, size, rotation_deg)
            if disc_style == "perspective"
            else self._flat_disc_transform(center, size, rotation_deg)
        )
        painter.setTransform(transform, True)
        disc = self._disc_image(max(1, int(size)))
        painter.setPen(QPen(QColor(255, 226, 201, 60), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRectF(-6, -6, size + 12, size + 12))
        painter.drawImage(QPointF(0, 0), disc)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1.4))
        painter.drawEllipse(QRectF(size * 0.44, size * 0.44, size * 0.12, size * 0.12))
        painter.restore()

    def _draw_spectrum_export(
        self,
        painter: QPainter,
        rect: QRectF,
        config: SequenceExportConfig,
        position_ms: int,
    ) -> None:
        self._draw_spectrum(painter, rect, config, position_ms)

    def _draw_spectrum(
        self,
        painter: QPainter,
        rect: QRectF,
        config: SequenceExportConfig,
        position_ms: int,
        *,
        center_override: QPointF | None = None,
        disc_size: float = 0.0,
        perspective: bool = False,
    ) -> None:
        if config.spectrum_layout == "radial":
            center = center_override or rect.center()
            self._draw_radial_spectrum(
                painter,
                center,
                config,
                position_ms,
                disc_size=disc_size,
                perspective=perspective,
            )
            return

        length = min(float(config.spectrum_length), rect.width() * 0.92)
        height = min(float(config.spectrum_height), rect.height() * 0.82)
        area = QRectF(
            rect.center().x() - length / 2.0,
            rect.center().y() - height / 2.0,
            length,
            height,
        )
        bands = self._bands_at(position_ms)
        count = max(1, len(bands))

        painter.save()
        if config.spectrum_mode == "wave":
            center_y = area.center().y()
            polyline = QPolygonF()
            for index, value in enumerate(bands):
                x = area.left() + (index / max(count - 1, 1)) * area.width()
                y = center_y - float(value) * area.height() * 0.46
                polyline.append(QPointF(x, y))
            painter.setPen(QPen(QColor(255, 145, 94, 110), 10.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(polyline)
            painter.setPen(QPen(QColor(255, 204, 158, 240), 4.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(polyline)
        else:
            gap = area.width() / count
            bar_width = max(2.0, gap * 0.56)
            for index, value in enumerate(bands):
                x = area.left() + index * gap + (gap - bar_width) / 2.0
                bar_height = max(6.0, float(value) * area.height())
                bar_rect = QRectF(x, area.bottom() - bar_height, bar_width, bar_height)
                color = QColor(255, 196, 133, int(85 + 160 * float(value)))
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(bar_rect, bar_width * 0.45, bar_width * 0.45)
        painter.restore()

    def _draw_radial_spectrum(
        self,
        painter: QPainter,
        center: QPointF,
        config: SequenceExportConfig,
        position_ms: int,
        *,
        disc_size: float,
        perspective: bool,
    ) -> None:
        bands = self._bands_at(position_ms)
        count = max(len(bands), 1)
        inner_radius = max(float(config.ring_inner_radius), 60.0)
        outer_radius = max(inner_radius + 8.0, float(config.ring_outer_radius))

        painter.save()
        if perspective and disc_size > 0:
            center_local = QPointF(disc_size / 2.0, disc_size / 2.0)
            inner_radius = max(inner_radius, disc_size * 0.67)
            outer_radius = max(outer_radius, disc_size * 0.92)
            painter.setTransform(self._record_transform(center, disc_size, self._rotation_degrees(position_ms)), True)
        else:
            painter.translate(center)
            center_local = QPointF(0.0, 0.0)

        if config.spectrum_mode == "wave":
            polygon = QPolygonF()
            for index, value in enumerate(bands):
                angle = (index / count) * math.tau - math.pi / 2.0
                radius = inner_radius + float(value) * (outer_radius - inner_radius)
                polygon.append(
                    QPointF(
                        center_local.x() + math.cos(angle) * radius,
                        center_local.y() + math.sin(angle) * radius,
                    )
                )
            painter.setPen(QPen(QColor(255, 204, 158, 230), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(polygon)
        else:
            for index, value in enumerate(bands):
                angle = (index / count) * math.tau - math.pi / 2.0
                direction = QPointF(math.cos(angle), math.sin(angle))
                start_radius = inner_radius
                end_radius = inner_radius + float(value) * (outer_radius - inner_radius)
                start = QPointF(
                    center_local.x() + direction.x() * start_radius,
                    center_local.y() + direction.y() * start_radius,
                )
                end = QPointF(
                    center_local.x() + direction.x() * end_radius,
                    center_local.y() + direction.y() * end_radius,
                )
                color = QColor(255, 196, 133, int(80 + 175 * float(value)))
                painter.setPen(QPen(color, 2.4 if value > 0.55 else 1.6, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(start, end)
        painter.restore()

    def _draw_lyrics_export(
        self,
        painter: QPainter,
        rect: QRectF,
        position_ms: int,
        *,
        show_panel: bool,
    ) -> None:
        panel = QRectF(
            rect.width() * 0.12,
            rect.height() * 0.12,
            rect.width() * 0.72,
            rect.height() * 0.72,
        )
        self._draw_lyric_panel(painter, panel, position_ms, show_panel=show_panel)

    def _draw_lyric_panel(
        self,
        painter: QPainter,
        panel: QRectF,
        position_ms: int,
        *,
        show_panel: bool,
    ) -> None:
        image_width = 920
        image_height = 980
        image = QImage(image_width, image_height, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)

        lyric_painter = QPainter(image)
        lyric_painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

        panel_rect = QRectF(42, 30, image_width - 84, image_height - 60)
        if show_panel:
            shadow_rect = panel_rect.adjusted(14, 18, 14, 18)
            lyric_painter.setPen(Qt.NoPen)
            lyric_painter.setBrush(QColor(0, 0, 0, 60))
            lyric_painter.drawRoundedRect(shadow_rect, 42, 42)

            panel_gradient = QLinearGradient(panel_rect.topLeft(), panel_rect.bottomLeft())
            panel_gradient.setColorAt(0.0, QColor(20, 22, 28, 120))
            panel_gradient.setColorAt(0.45, QColor(18, 20, 26, 165))
            panel_gradient.setColorAt(1.0, QColor(14, 16, 21, 132))
            lyric_painter.setBrush(panel_gradient)
            lyric_painter.setPen(QPen(QColor(255, 255, 255, 36), 2))
            lyric_painter.drawRoundedRect(panel_rect, 36, 36)

            lyric_painter.setPen(QPen(QColor(255, 201, 146, 115), 3))
            lyric_painter.drawLine(
                QPointF(panel_rect.left() + 28, panel_rect.top() + 72),
                QPointF(panel_rect.left() + 28, panel_rect.bottom() - 72),
            )

        lines = self.project.lyrics
        current_index, progress = current_lyric_state(lines, position_ms)
        vertical_trim = max(0, self.project.lyric_vertical_trim_px)
        text_bounds = panel_rect.adjusted(74, 64 + vertical_trim, -56, -(64 + vertical_trim))
        wrap_width = text_bounds.width() * (self.project.lyric_wrap_width_percent / 100.0)
        visible_height = text_bounds.height() * (self.project.lyric_panel_height_percent / 100.0)
        text_rect = QRectF(
            text_bounds.left(),
            text_bounds.center().y() - visible_height / 2.0,
            wrap_width,
            visible_height,
        )
        line_height = 142
        anchor = text_rect.center().y()
        scroll_value = (current_index + progress) * line_height

        highlight_font = QFont("Microsoft YaHei UI", 35)
        highlight_font.setBold(True)
        normal_font = QFont("Microsoft YaHei UI", 27)
        text_flags = Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap

        lyric_painter.save()
        lyric_painter.setClipRect(text_rect.adjusted(-10, -8, 10, 8))
        for index, line in enumerate(lines):
            y = anchor + index * line_height - scroll_value
            if y < text_rect.top() - 120 or y > text_rect.bottom() + 120:
                continue

            distance = abs(index - current_index - progress)
            emphasis = max(0.0, 1.0 - min(distance / 3.0, 1.0))
            lyric_painter.setFont(highlight_font if distance < 0.6 else normal_font)
            alpha = int(70 + emphasis * 185)
            color = QColor(244, 245, 247, alpha)
            if distance < 0.6:
                color = QColor(255, 214, 173, 250)

            line_rect = QRectF(text_rect.left(), y - 66, text_rect.width(), 132)
            if distance < 0.6:
                lyric_painter.setPen(QColor(0, 0, 0, 120))
                lyric_painter.drawText(line_rect.translated(0, 4), text_flags, line.text)
            lyric_painter.setPen(color)
            lyric_painter.drawText(line_rect, text_flags, line.text)
        lyric_painter.restore()

        if show_panel:
            fade_padding = 86
            top_fade = QLinearGradient(0, panel_rect.top(), 0, text_rect.top() + fade_padding)
            top_fade.setColorAt(0.0, QColor(17, 18, 23, 230))
            top_fade.setColorAt(1.0, QColor(17, 18, 23, 0))
            lyric_painter.fillRect(
                QRectF(panel_rect.left(), panel_rect.top(), panel_rect.width(), text_rect.top() - panel_rect.top() + fade_padding),
                top_fade,
            )

            bottom_fade = QLinearGradient(0, text_rect.bottom() - fade_padding, 0, panel_rect.bottom())
            bottom_fade.setColorAt(0.0, QColor(17, 18, 23, 0))
            bottom_fade.setColorAt(1.0, QColor(17, 18, 23, 230))
            lyric_painter.fillRect(
                QRectF(panel_rect.left(), text_rect.bottom() - fade_padding, panel_rect.width(), panel_rect.bottom() - text_rect.bottom() + fade_padding),
                bottom_fade,
            )

        lyric_painter.end()

        src = QPolygonF(
            [
                panel_rect.topLeft(),
                panel_rect.topRight(),
                panel_rect.bottomRight(),
                panel_rect.bottomLeft(),
            ]
        )
        dst = QPolygonF(
            [
                QPointF(panel.left() + 90, panel.top() + 22),
                QPointF(panel.right() - 18, panel.top() + 4),
                QPointF(panel.right() - 66, panel.bottom() - 6),
                QPointF(panel.left() + 14, panel.bottom() - 36),
            ]
        )
        transform = QTransform.quadToQuad(src, dst)

        painter.save()
        if not transform.isIdentity():
            painter.setTransform(transform, True)
            painter.drawImage(QPointF(0, 0), image)
        else:
            painter.drawImage(panel, image)
        painter.restore()
