from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTextOption,
    QTransform,
)
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QMainWindow, QWidget

from .audio_tools import AudioAnalysis
from .lyrics import current_lyric_state
from .models import ProjectConfig


class PlayerPreviewWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = ProjectConfig()
        self.analysis: AudioAnalysis | None = None
        self.position_ms = 0
        self.is_playing = False

        self._background_pixmap: QPixmap | None = None
        self._cover_pixmap: QPixmap | None = None
        self._vinyl_pixmap: QPixmap | None = None
        self._background_path = ""
        self._cover_path = ""

        self.setMinimumSize(QSize(880, 520))
        self._load_builtin_assets()

    def set_project(self, project: ProjectConfig) -> None:
        self.project = project
        self._load_assets_if_needed()
        self.update()

    def set_analysis(self, analysis: AudioAnalysis | None) -> None:
        self.analysis = analysis
        self.update()

    def set_position(self, position_ms: int) -> None:
        self.position_ms = max(0, int(position_ms))
        self.update()

    def set_playing(self, is_playing: bool) -> None:
        self.is_playing = is_playing
        self.update()

    def _load_assets_if_needed(self) -> None:
        if self.project.background_path != self._background_path:
            self._background_path = self.project.background_path
            self._background_pixmap = self._load_pixmap(self.project.background_path)
        if self.project.cover_path != self._cover_path:
            self._cover_path = self.project.cover_path
            self._cover_pixmap = self._load_pixmap(self.project.cover_path)

    def _load_builtin_assets(self) -> None:
        image_dir = Path.cwd() / "resource" / "image"
        candidates = [
            image_dir / "黑胶唱片_500.png",
            *sorted(image_dir.glob("*黑胶*.png")),
            *sorted(image_dir.glob("*.png")),
        ]
        for path in candidates:
            if not path.exists():
                continue
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self._vinyl_pixmap = pixmap
                break

    def _load_pixmap(self, raw_path: str) -> QPixmap | None:
        if not raw_path:
            return None
        path = Path(raw_path)
        if not path.exists():
            return None
        pixmap = QPixmap(str(path))
        return pixmap if not pixmap.isNull() else None

    def paintEvent(self, event) -> None:  # type: ignore[override]
        self._load_assets_if_needed()

        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
            | QPainter.TextAntialiasing
        )
        painter.fillRect(self.rect(), QColor("#090a0d"))

        scene_width, scene_height = (1920.0, 1080.0)
        if self.project.aspect_ratio == "4:3":
            scene_width, scene_height = (1440.0, 1080.0)

        scale = min(self.width() / scene_width, self.height() / scene_height)
        viewport_width = scene_width * scale
        viewport_height = scene_height * scale
        offset_x = (self.width() - viewport_width) / 2.0
        offset_y = (self.height() - viewport_height) / 2.0

        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)
        self._paint_scene(painter, QRectF(0, 0, scene_width, scene_height))

    def _paint_scene(self, painter: QPainter, rect: QRectF) -> None:
        self._draw_background(painter, rect)

        title = self.project.title or "未命名歌曲"
        artist = self.project.artist or "未设置歌手"
        description = self.project.description

        card_center = QPointF(rect.width() * 0.29, rect.height() * 0.52)
        card_size = rect.height() * 0.36
        lyric_height = rect.height() * 0.58
        lyric_center_y = rect.height() * 0.485
        lyric_panel = QRectF(
            rect.width() * 0.52,
            lyric_center_y - lyric_height / 2.0,
            rect.width() * 0.39,
            lyric_height,
        )

        self._draw_glow(painter, rect, card_center, card_size)
        self._draw_info_block(painter, rect, title, artist, description)
        self._draw_spectrum_ring(painter, card_center, card_size)
        self._draw_cover_card(painter, card_center, card_size)
        self._draw_lyric_panel(painter, lyric_panel)

    def _draw_background(self, painter: QPainter, rect: QRectF) -> None:
        if self._background_pixmap:
            target_ratio = rect.width() / rect.height()
            source_ratio = self._background_pixmap.width() / max(self._background_pixmap.height(), 1)

            if source_ratio > target_ratio:
                source_height = self._background_pixmap.height()
                source_width = int(source_height * target_ratio)
                source_x = int((self._background_pixmap.width() - source_width) / 2)
                source = QRectF(source_x, 0, source_width, source_height)
            else:
                source_width = self._background_pixmap.width()
                source_height = int(source_width / target_ratio)
                source_y = int((self._background_pixmap.height() - source_height) / 2)
                source = QRectF(0, source_y, source_width, source_height)
            painter.drawPixmap(rect, self._background_pixmap, source)
        else:
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, QColor("#102230"))
            gradient.setColorAt(0.55, QColor("#09131c"))
            gradient.setColorAt(1.0, QColor("#050608"))
            painter.fillRect(rect, gradient)

        painter.fillRect(rect, QColor(5, 7, 10, 160))

        overlay = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        overlay.setColorAt(0.0, QColor(8, 10, 12, 40))
        overlay.setColorAt(0.45, QColor(5, 7, 10, 120))
        overlay.setColorAt(1.0, QColor(4, 6, 9, 205))
        painter.fillRect(rect, overlay)

        vignette = QRadialGradient(QPointF(rect.width() * 0.3, rect.height() * 0.45), rect.width() * 0.78)
        vignette.setColorAt(0.0, QColor(255, 190, 115, 22))
        vignette.setColorAt(0.4, QColor(25, 32, 38, 16))
        vignette.setColorAt(1.0, QColor(3, 5, 8, 220))
        painter.fillRect(rect, vignette)

    def _draw_glow(self, painter: QPainter, rect: QRectF, center: QPointF, card_size: float) -> None:
        glow = QRadialGradient(center, card_size * 1.35)
        glow.setColorAt(0.0, QColor(255, 173, 92, 110))
        glow.setColorAt(0.4, QColor(255, 124, 74, 40))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, glow)

    def _draw_info_block(
        self,
        painter: QPainter,
        rect: QRectF,
        title: str,
        artist: str,
        description: str,
    ) -> None:
        left = rect.width() * 0.08
        top = rect.height() * 0.12
        max_width = rect.width() * 0.34

        label_font = QFont("Microsoft YaHei UI", 12)
        label_font.setLetterSpacing(QFont.AbsoluteSpacing, 2.8)
        painter.setFont(label_font)
        painter.setPen(QColor(231, 174, 110, 210))
        painter.drawText(QPointF(left, top), "NOW PLAYING")

        title_font = QFont("Microsoft YaHei UI", 24)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#f6f5f2"))
        title_rect = QRectF(left, top + 18, max_width, 88)
        painter.drawText(title_rect, Qt.TextWordWrap, title)

        artist_font = QFont("Microsoft YaHei UI", 14)
        painter.setFont(artist_font)
        painter.setPen(QColor(230, 231, 236, 170))
        painter.drawText(QRectF(left, top + 100, max_width, 36), Qt.AlignLeft | Qt.AlignVCenter, artist)

        painter.setFont(QFont("Microsoft YaHei UI", 11))
        painter.setPen(QColor(228, 233, 239, 180))
        description_rect = QRectF(left, top + 150, max_width, 180)
        if description.strip():
            option = QTextOption()
            option.setWrapMode(QTextOption.WordWrap)
            painter.drawText(description_rect, description, option)

    def _record_transform(self, center: QPointF, size: float) -> QTransform:
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(-17.0, Qt.YAxis, 920.0)
        transform.rotate(self.position_ms * 0.018)
        transform.translate(-size / 2.0, -size / 2.0)
        return transform

    def _draw_cover_card(self, painter: QPainter, center: QPointF, size: float) -> None:
        painter.save()

        shadow_rect = QRectF(center.x() - size * 0.48, center.y() + size * 0.28, size * 0.96, size * 0.18)
        shadow_gradient = QRadialGradient(shadow_rect.center(), shadow_rect.width() * 0.65)
        shadow_gradient.setColorAt(0.0, QColor(0, 0, 0, 130))
        shadow_gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(shadow_gradient)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(shadow_rect)

        transform = self._record_transform(center, size)
        painter.setTransform(transform, True)

        disc = self._disc_pixmap(int(size))
        rim_rect = QRectF(-6, -6, size + 12, size + 12)
        painter.setPen(QPen(QColor(255, 226, 201, 60), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(rim_rect)
        painter.drawPixmap(QPointF(0, 0), disc)

        painter.setPen(QPen(QColor(255, 255, 255, 90), 1.4))
        painter.drawEllipse(QRectF(size * 0.44, size * 0.44, size * 0.12, size * 0.12))
        painter.restore()

    def _disc_pixmap(self, size: int) -> QPixmap:
        target = QPixmap(size, size)
        target.fill(Qt.transparent)

        painter = QPainter(target)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        disc_path = QPainterPath()
        disc_path.addEllipse(QRectF(0, 0, size, size))
        painter.setClipPath(disc_path)

        if self._vinyl_pixmap:
            source = self._vinyl_pixmap
            side = min(source.width(), source.height())
            source_rect = QRectF(
                (source.width() - side) / 2.0,
                (source.height() - side) / 2.0,
                side,
                side,
            )
            painter.drawPixmap(QRectF(0, 0, size, size), source, source_rect)
        else:
            base = QRadialGradient(QPointF(size * 0.44, size * 0.36), size * 0.72)
            base.setColorAt(0.0, QColor("#3c4047"))
            base.setColorAt(0.45, QColor("#14171b"))
            base.setColorAt(1.0, QColor("#050608"))
            painter.fillRect(QRectF(0, 0, size, size), base)

        groove_pen = QPen(QColor(255, 255, 255, 16), 1)
        painter.setPen(groove_pen)
        painter.setBrush(Qt.NoBrush)
        for ratio in (0.70, 0.76, 0.82, 0.88, 0.94):
            radius = size * ratio / 2.0
            painter.drawEllipse(QPointF(size / 2.0, size / 2.0), radius, radius)

        painter.setClipping(False)
        label_rect = QRectF(size * 0.24, size * 0.24, size * 0.52, size * 0.52)
        label_path = QPainterPath()
        label_path.addEllipse(label_rect)
        painter.setClipPath(label_path)

        if self._cover_pixmap:
            source = self._cover_pixmap
            side = min(source.width(), source.height())
            source_rect = QRectF(
                (source.width() - side) / 2.0,
                (source.height() - side) / 2.0,
                side,
                side,
            )
            painter.drawPixmap(label_rect, source, source_rect)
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

    def _draw_spectrum_ring(self, painter: QPainter, center: QPointF, size: float) -> None:
        bands = self.analysis.bands_at(self.position_ms) if self.analysis else np.zeros(72, dtype=np.float32)
        count = max(len(bands), 1)
        radius = size * 0.67
        center_local = QPointF(size / 2.0, size / 2.0)

        painter.save()
        painter.setTransform(self._record_transform(center, size), True)
        for index, value in enumerate(bands):
            angle = (index / count) * math.tau - math.pi / 2.0
            direction = QPointF(math.cos(angle), math.sin(angle))
            start = QPointF(
                center_local.x() + direction.x() * radius,
                center_local.y() + direction.y() * radius,
            )

            depth = max(0.24, 0.22 + (direction.y() + 1.0) * 0.38)
            bar_length = 16.0 + float(value) * 102.0
            end = QPointF(
                center_local.x() + direction.x() * (radius + bar_length),
                center_local.y() + direction.y() * (radius + bar_length),
            )
            color = QColor(255, 196, 133, int(70 + 155 * depth))
            painter.setPen(QPen(color, 2.4 if value > 0.55 else 1.6, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(start, end)
        painter.restore()

    def _draw_lyric_panel(self, painter: QPainter, panel: QRectF) -> None:
        image_width = 920
        image_height = 980
        image = QImage(image_width, image_height, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)

        lyric_painter = QPainter(image)
        lyric_painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

        panel_rect = QRectF(42, 30, image_width - 84, image_height - 60)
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
        current_index, progress = current_lyric_state(lines, self.position_ms)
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
            font = highlight_font if distance < 0.6 else normal_font
            lyric_painter.setFont(font)

            alpha = int(70 + emphasis * 185)
            color = QColor(244, 245, 247, alpha)
            if distance < 0.6:
                color = QColor(255, 214, 173, 250)

            rect = QRectF(text_rect.left(), y - 66, text_rect.width(), 132)
            if distance < 0.6:
                lyric_painter.setPen(QColor(0, 0, 0, 120))
                lyric_painter.drawText(rect.translated(0, 4), text_flags, line.text)
            lyric_painter.setPen(color)
            lyric_painter.drawText(rect, text_flags, line.text)
        lyric_painter.restore()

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

    def _format_time(self, value_ms: int) -> str:
        total_seconds = max(0, int(value_ms // 1000))
        minutes, seconds = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"


class DetachedPreviewWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("MusicM - 独立预览")
        self.resize(1280, 720)
        self.preview_widget = PlayerPreviewWidget(self)
        self.setCentralWidget(self.preview_widget)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.hide()
        event.ignore()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key_F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
            event.accept()
            return
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
            event.accept()
            return
        super().keyPressEvent(event)
