from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .models import LyricLine


class LyricTimelineWidget(QWidget):
    seekRequested = Signal(int)
    rowSelected = Signal(int)
    timestampChanged = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lyrics: list[LyricLine] = []
        self._duration_ms = 0
        self._position_ms = 0
        self._selected_row = -1
        self._hover_row = -1
        self._drag_row = -1
        self._drag_offset_ms = 0
        self.setMinimumHeight(150)
        self.setMouseTracking(True)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(640, 158)

    def set_data(self, lyrics: list[LyricLine], duration_ms: int) -> None:
        self._lyrics = lyrics
        self._duration_ms = max(0, int(duration_ms))
        self.update()

    def set_position(self, position_ms: int) -> None:
        self._position_ms = max(0, int(position_ms))
        self.update()

    def set_selected_row(self, row: int) -> None:
        self._selected_row = row
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

        outer = self.rect().adjusted(4, 4, -4, -4)
        panel = QPainterPath()
        panel.addRoundedRect(QRectF(outer), 18, 18)
        painter.fillPath(panel, QColor("#12171d"))
        painter.setPen(QPen(QColor(255, 255, 255, 20), 1))
        painter.drawPath(panel)

        lane = self._lane_rect()
        painter.fillRect(lane, QColor(255, 255, 255, 14))
        painter.setPen(Qt.NoPen)

        if self._duration_ms > 0:
            progress_width = lane.width() * min(max(self._position_ms / self._duration_ms, 0.0), 1.0)
            painter.fillRect(QRectF(lane.left(), lane.top(), progress_width, lane.height()), QColor(255, 180, 103, 34))

        self._draw_grid(painter, lane)
        self._draw_markers(painter, lane)
        self._draw_playhead(painter, lane)
        self._draw_footer_text(painter)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.LeftButton:
            return

        marker_row = self._marker_hit_test(event.position())
        if marker_row >= 0:
            self._drag_row = marker_row
            self._drag_offset_ms = (self._lyrics[marker_row].start_ms or 0) - self._x_to_ms(event.position().x())
            self._selected_row = marker_row
            self.rowSelected.emit(marker_row)
            self.update()
            return

        if self._lane_rect().contains(event.position()):
            self.seekRequested.emit(self._x_to_ms(event.position().x()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._drag_row >= 0:
            updated_ms = self._x_to_ms(event.position().x()) + self._drag_offset_ms
            updated_ms = max(0, min(updated_ms, self._duration_ms or updated_ms))
            self.timestampChanged.emit(self._drag_row, updated_ms)
            return

        hover_row = self._marker_hit_test(event.position())
        if hover_row != self._hover_row:
            self._hover_row = hover_row
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._drag_row = -1

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.LeftButton:
            return
        if self._selected_row >= 0 and self._lane_rect().contains(event.position()):
            self.timestampChanged.emit(self._selected_row, self._x_to_ms(event.position().x()))

    def _lane_rect(self) -> QRectF:
        return QRectF(28, 34, max(120, self.width() - 56), 44)

    def _draw_grid(self, painter: QPainter, lane: QRectF) -> None:
        if self._duration_ms <= 0:
            return
        painter.save()
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
            x = lane.left() + lane.width() * fraction
            painter.setPen(QPen(QColor(255, 255, 255, 24), 1))
            painter.drawLine(QPointF(x, lane.top() - 10), QPointF(x, lane.bottom() + 12))
        painter.restore()

    def _draw_markers(self, painter: QPainter, lane: QRectF) -> None:
        painter.save()
        for row, line in enumerate(self._lyrics):
            if line.start_ms is None or self._duration_ms <= 0:
                continue

            x = self._ms_to_x(line.start_ms)
            center = QPointF(x, lane.center().y())
            is_selected = row == self._selected_row
            is_hovered = row == self._hover_row

            line_color = QColor(255, 194, 128, 230 if is_selected else 140)
            painter.setPen(QPen(line_color, 2 if is_selected else 1.2))
            painter.drawLine(QPointF(x, lane.top() - 4), QPointF(x, lane.bottom() + 6))

            radius = 7 if is_selected else 5.4
            fill = QColor(255, 187, 109, 255 if is_selected else 180)
            if is_hovered and not is_selected:
                fill = QColor(255, 214, 171, 220)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor(20, 20, 25, 180), 1))
            painter.drawEllipse(center, radius, radius)

            if is_selected or is_hovered:
                painter.setFont(QFont("Microsoft YaHei UI", 9))
                painter.setPen(QColor(235, 239, 244, 210))
                label = f"{row + 1}. {line.text[:16]}"
                painter.drawText(QRectF(x - 80, lane.top() - 26, 160, 20), Qt.AlignCenter, label)
        painter.restore()

    def _draw_playhead(self, painter: QPainter, lane: QRectF) -> None:
        if self._duration_ms <= 0:
            return
        x = self._ms_to_x(self._position_ms)
        painter.save()
        painter.setPen(QPen(QColor(235, 241, 248, 230), 2))
        painter.drawLine(QPointF(x, lane.top() - 14), QPointF(x, lane.bottom() + 16))
        painter.setBrush(QColor(245, 247, 250, 240))
        painter.setPen(Qt.NoPen)
        triangle = QPainterPath()
        triangle.moveTo(x, lane.top() - 16)
        triangle.lineTo(x - 6, lane.top() - 28)
        triangle.lineTo(x + 6, lane.top() - 28)
        triangle.closeSubpath()
        painter.drawPath(triangle)
        painter.restore()

    def _draw_footer_text(self, painter: QPainter) -> None:
        painter.save()
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.setPen(QColor(214, 221, 228, 160))
        timed_count = len([line for line in self._lyrics if line.start_ms is not None])
        summary = f"已定时 {timed_count} / {len(self._lyrics)} 行"
        if self._selected_row >= 0 and self._selected_row < len(self._lyrics):
            line = self._lyrics[self._selected_row]
            summary = f"当前行 {self._selected_row + 1}: {line.text}"
        painter.drawText(QRectF(24, 92, self.width() - 48, 24), Qt.AlignLeft | Qt.AlignVCenter, summary)

        painter.setPen(QColor(255, 195, 134, 180))
        painter.drawText(
            QRectF(24, 116, self.width() - 48, 22),
            Qt.AlignLeft | Qt.AlignVCenter,
            "拖拽标记可微调时间，双击时间轴可把当前选中行放到点击位置。",
        )
        painter.restore()

    def _marker_hit_test(self, pos: QPointF) -> int:
        if self._duration_ms <= 0:
            return -1
        lane = self._lane_rect()
        if pos.y() < lane.top() - 20 or pos.y() > lane.bottom() + 22:
            return -1

        best_row = -1
        best_distance = 12.0
        for row, line in enumerate(self._lyrics):
            if line.start_ms is None:
                continue
            distance = abs(self._ms_to_x(line.start_ms) - pos.x())
            if distance < best_distance:
                best_distance = distance
                best_row = row
        return best_row

    def _ms_to_x(self, value_ms: int) -> float:
        lane = self._lane_rect()
        if self._duration_ms <= 0:
            return lane.left()
        return lane.left() + lane.width() * min(max(value_ms / self._duration_ms, 0.0), 1.0)

    def _x_to_ms(self, x: float) -> int:
        lane = self._lane_rect()
        if self._duration_ms <= 0:
            return 0
        ratio = (x - lane.left()) / max(lane.width(), 1.0)
        ratio = min(max(ratio, 0.0), 1.0)
        return int(ratio * self._duration_ms)
