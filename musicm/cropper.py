from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class FixedCropWidget(QWidget):
    def __init__(self, pixmap: QPixmap, aspect_ratio: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._aspect_ratio = aspect_ratio
        self._zoom = 1.0
        self._offset = QPointF(0.0, 0.0)
        self._drag_start: QPointF | None = None
        self._drag_offset_origin = QPointF(0.0, 0.0)
        self.setMinimumSize(760, 520)
        self.setMouseTracking(True)

    def set_zoom_factor(self, zoom: float) -> None:
        self._zoom = max(1.0, min(zoom, 4.5))
        self._offset = self._clamp_offset(self._offset, self._image_rect())
        self.update()

    def reset_view(self) -> None:
        self._zoom = 1.0
        self._offset = QPointF(0.0, 0.0)
        self.update()

    def crop_rect_on_screen(self) -> QRectF:
        available = self.rect().adjusted(28, 28, -28, -28)
        width = available.width()
        height = width / self._aspect_ratio
        if height > available.height():
            height = available.height()
            width = height * self._aspect_ratio
        left = available.center().x() - width / 2.0
        top = available.center().y() - height / 2.0
        return QRectF(left, top, width, height)

    def _base_scale(self) -> float:
        crop_rect = self.crop_rect_on_screen()
        return max(
            crop_rect.width() / max(self._pixmap.width(), 1),
            crop_rect.height() / max(self._pixmap.height(), 1),
        )

    def _image_rect(self) -> QRectF:
        rect = self._image_rect_without_clamp()
        clamped_offset = self._clamp_offset(self._offset, rect)
        if clamped_offset != self._offset:
            self._offset = clamped_offset
            rect = self._image_rect_without_clamp()
        return rect

    def _image_rect_without_clamp(self) -> QRectF:
        scale = self._base_scale() * self._zoom
        width = self._pixmap.width() * scale
        height = self._pixmap.height() * scale
        crop_rect = self.crop_rect_on_screen()
        left = crop_rect.center().x() - width / 2.0 + self._offset.x()
        top = crop_rect.center().y() - height / 2.0 + self._offset.y()
        return QRectF(left, top, width, height)

    def _clamp_offset(self, offset: QPointF, rect: QRectF) -> QPointF:
        crop_rect = self.crop_rect_on_screen()
        x = offset.x()
        y = offset.y()

        left_gap = rect.left() - crop_rect.left()
        right_gap = crop_rect.right() - rect.right()
        if left_gap > 0:
            x -= left_gap
        elif right_gap > 0:
            x += right_gap

        top_gap = rect.top() - crop_rect.top()
        bottom_gap = crop_rect.bottom() - rect.bottom()
        if top_gap > 0:
            y -= top_gap
        elif bottom_gap > 0:
            y += bottom_gap

        return QPointF(x, y)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#0c0f13"))

        image_rect = self._image_rect()
        painter.drawPixmap(image_rect, self._pixmap, QRectF(0, 0, self._pixmap.width(), self._pixmap.height()))

        crop_rect = self.crop_rect_on_screen()
        mask = QPainterPath()
        mask.addRect(QRectF(self.rect()))
        clear_area = QPainterPath()
        clear_area.addRect(crop_rect)
        painter.fillPath(mask.subtracted(clear_area), QColor(0, 0, 0, 132))

        painter.setPen(QPen(QColor(255, 219, 184, 230), 2))
        painter.drawRect(crop_rect)

        grid_pen = QPen(QColor(255, 255, 255, 60), 1, Qt.DashLine)
        painter.setPen(grid_pen)
        for fraction in (1 / 3, 2 / 3):
            x = crop_rect.left() + crop_rect.width() * fraction
            y = crop_rect.top() + crop_rect.height() * fraction
            painter.drawLine(QPointF(x, crop_rect.top()), QPointF(x, crop_rect.bottom()))
            painter.drawLine(QPointF(crop_rect.left(), y), QPointF(crop_rect.right(), y))

        painter.setPen(QColor(255, 235, 212, 170))
        painter.drawText(
            QRectF(24, self.height() - 34, self.width() - 48, 22),
            Qt.AlignCenter,
            "拖拽图片调整位置，使用滑块缩放，裁剪框比例固定。",
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.LeftButton:
            return
        self._drag_start = event.position()
        self._drag_offset_origin = QPointF(self._offset)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._drag_start is None:
            return
        delta = event.position() - self._drag_start
        proposed = QPointF(
            self._drag_offset_origin.x() + delta.x(),
            self._drag_offset_origin.y() + delta.y(),
        )
        self._offset = self._clamp_offset(proposed, self._image_rect_without_clamp())
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._drag_start = None

    def render_cropped_image(self, output_size: QSize) -> QImage:
        crop_rect = self.crop_rect_on_screen()
        image_rect = self._image_rect()
        scale = image_rect.width() / max(self._pixmap.width(), 1)

        source_left = (crop_rect.left() - image_rect.left()) / scale
        source_top = (crop_rect.top() - image_rect.top()) / scale
        source_width = crop_rect.width() / scale
        source_height = crop_rect.height() / scale

        source = QRect(
            max(0, int(round(source_left))),
            max(0, int(round(source_top))),
            min(self._pixmap.width(), int(round(source_width))),
            min(self._pixmap.height(), int(round(source_height))),
        )
        image = self._pixmap.toImage().copy(source)
        return image.scaled(output_size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class ImageCropDialog(QDialog):
    def __init__(
        self,
        source_path: str | Path,
        aspect_ratio: float,
        output_size: QSize,
        title: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.source_path = str(source_path)
        self.output_size = output_size
        self.setWindowTitle(title)
        self.resize(920, 700)

        pixmap = QPixmap(self.source_path)
        if pixmap.isNull():
            raise ValueError(f"无法加载图片: {self.source_path}")

        layout = QVBoxLayout(self)
        self.crop_widget = FixedCropWidget(pixmap, aspect_ratio, self)
        layout.addWidget(self.crop_widget, 1)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("缩放"))
        self.zoom_slider = QSlider(Qt.Horizontal, self)
        self.zoom_slider.setRange(100, 450)
        self.zoom_slider.setValue(100)
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        reset_button = QPushButton("重置视图", self)
        reset_button.clicked.connect(self._reset_view)
        size_label = QLabel(f"输出尺寸: {output_size.width()} x {output_size.height()}", self)
        controls.addWidget(self.zoom_slider, 1)
        controls.addWidget(reset_button)
        controls.addWidget(size_label)
        layout.addLayout(controls)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_zoom_changed(self, value: int) -> None:
        self.crop_widget.set_zoom_factor(value / 100.0)

    def _reset_view(self) -> None:
        self.zoom_slider.setValue(100)
        self.crop_widget.reset_view()

    def save_to(self, output_path: str | Path) -> str:
        image = self.crop_widget.render_cropped_image(self.output_size)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(str(path))
        return str(path)
