from __future__ import annotations

from pathlib import Path
import threading

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QProgressDialog,
    QSpinBox,
    QVBoxLayout,
)

from ..audio_tools import AudioAnalysis, load_or_create_analysis
from ..models import ProjectConfig
from .jobs import export_png_sequence, export_png_sequence_parallel
from .models import SequenceExportConfig, available_parallel_workers
from .renderers import SequenceFrameRenderer


class _SequenceExportWorker(QObject):
    progress_changed = Signal(int, int, str)
    finished = Signal(int, str, bool)
    failed = Signal(str)

    def __init__(
        self,
        project: ProjectConfig,
        analysis: AudioAnalysis | None,
        config: SequenceExportConfig,
        duration_ms: int,
    ) -> None:
        super().__init__()
        self.project = project
        self.analysis = analysis
        self.config = config
        self.duration_ms = duration_ms
        self._cancel_event = threading.Event()

    @Slot()
    def run(self) -> None:
        analysis = self.analysis
        duration_ms = self.duration_ms
        if self.config.export_type in {"spectrum", "combo"} and analysis is None:
            if not self.project.audio_path:
                self.failed.emit("当前导出类型需要已加载音频。")
                return
            analysis = load_or_create_analysis(
                self.project.audio_path,
                Path.cwd() / ".musicm_cache",
            )
            if duration_ms <= 0:
                duration_ms = analysis.duration_ms

        def on_progress(done: int, total: int, output_path: Path) -> bool:
            self.progress_changed.emit(done, total, str(output_path))
            return not self._cancel_event.is_set()

        try:
            if self.config.resolved_parallel_workers() > 1:
                exported = export_png_sequence_parallel(
                    self.project,
                    analysis,
                    self.config,
                    duration_ms=duration_ms,
                    progress_callback=on_progress,
                    cancel_event=self._cancel_event,
                )
            else:
                renderer = SequenceFrameRenderer(self.project, analysis)
                exported = export_png_sequence(
                    renderer,
                    self.config,
                    duration_ms=duration_ms,
                    progress_callback=on_progress,
                )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return

        self.finished.emit(exported, self.config.output_dir, self._cancel_event.is_set())

    @Slot()
    def cancel(self) -> None:
        self._cancel_event.set()


class SequenceExportDialog(QDialog):
    def __init__(
        self,
        project: ProjectConfig,
        analysis: AudioAnalysis | None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.analysis = analysis
        self._export_thread: QThread | None = None
        self._export_worker: _SequenceExportWorker | None = None
        self._progress_dialog: QProgressDialog | None = None

        self.setWindowTitle("PNG 序列导出")
        self.resize(620, 640)
        self._build_ui()
        self._sync_visibility()
        self._refresh_defaults()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        common_group = QGroupBox("通用")
        common_form = QFormLayout(common_group)
        self.export_type_combo = QComboBox()
        self.export_type_combo.addItem("音频频谱", "spectrum")
        self.export_type_combo.addItem("唱片", "disc")
        self.export_type_combo.addItem("唱片 + 频谱", "combo")
        self.export_type_combo.addItem("歌词展示", "lyrics")
        self.export_type_combo.currentIndexChanged.connect(self._on_export_type_changed)

        self.width_spin = QSpinBox()
        self.width_spin.setRange(256, 4096)
        self.width_spin.setValue(1920)
        self.height_spin = QSpinBox()
        self.height_spin.setRange(256, 4096)
        self.height_spin.setValue(1080)
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 120)
        self.fps_spin.setValue(30)
        self.parallel_workers_spin = QSpinBox()
        self.parallel_workers_spin.setRange(0, available_parallel_workers())
        self.parallel_workers_spin.setSpecialValueText("Auto")
        self.parallel_workers_spin.setValue(0)
        self.prefix_edit = QLineEdit("musicm")
        self.output_dir_edit = QLineEdit(str(Path.cwd() / "exports" / "musicm"))
        self.output_browse_button = QPushButton("选择文件夹")
        self.output_browse_button.clicked.connect(self._browse_output_dir)

        size_row = QHBoxLayout()
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("x"))
        size_row.addWidget(self.height_spin)

        output_row = QHBoxLayout()
        output_row.addWidget(self.output_dir_edit, 1)
        output_row.addWidget(self.output_browse_button)

        common_form.addRow("导出类型", self.export_type_combo)
        common_form.addRow("输出尺寸", size_row)
        common_form.addRow("帧率", self.fps_spin)
        common_form.addRow("并行线程", self.parallel_workers_spin)
        common_form.addRow("命名前缀", self.prefix_edit)
        common_form.addRow("输出目录", output_row)
        common_form.addRow("背景", QLabel("固定透明背景"))

        self.spectrum_group = QGroupBox("频谱")
        spectrum_form = QFormLayout(self.spectrum_group)
        self.spectrum_mode_combo = QComboBox()
        self.spectrum_mode_combo.addItem("柱状频谱", "bars")
        self.spectrum_mode_combo.addItem("波谱", "wave")
        self.spectrum_layout_combo = QComboBox()
        self.spectrum_layout_combo.addItem("横向", "horizontal")
        self.spectrum_layout_combo.addItem("环向", "radial")
        self.spectrum_layout_combo.currentIndexChanged.connect(self._sync_visibility)
        self.spectrum_length_spin = QSpinBox()
        self.spectrum_length_spin.setRange(80, 4000)
        self.spectrum_length_spin.setValue(1440)
        self.spectrum_height_spin = QSpinBox()
        self.spectrum_height_spin.setRange(40, 2000)
        self.spectrum_height_spin.setValue(420)
        self.ring_inner_spin = QSpinBox()
        self.ring_inner_spin.setRange(20, 2000)
        self.ring_inner_spin.setValue(240)
        self.ring_outer_spin = QSpinBox()
        self.ring_outer_spin.setRange(30, 2400)
        self.ring_outer_spin.setValue(360)
        spectrum_form.addRow("显示方式", self.spectrum_mode_combo)
        spectrum_form.addRow("显示布局", self.spectrum_layout_combo)
        spectrum_form.addRow("横向长度", self.spectrum_length_spin)
        spectrum_form.addRow("横向高度", self.spectrum_height_spin)
        spectrum_form.addRow("内半径", self.ring_inner_spin)
        spectrum_form.addRow("外半径", self.ring_outer_spin)

        self.disc_group = QGroupBox("唱片")
        disc_form = QFormLayout(self.disc_group)
        self.disc_style_combo = QComboBox()
        self.disc_style_combo.addItem("平面导出", "flat")
        self.disc_style_combo.addItem("3D 立体导出", "perspective")
        self.disc_size_spin = QSpinBox()
        self.disc_size_spin.setRange(120, 2400)
        self.disc_size_spin.setValue(700)
        disc_form.addRow("导出样式", self.disc_style_combo)
        disc_form.addRow("唱片尺寸", self.disc_size_spin)

        self.lyrics_group = QGroupBox("歌词")
        lyrics_form = QFormLayout(self.lyrics_group)
        self.lyrics_show_panel_check = QCheckBox("保留圆角背景板")
        self.lyrics_show_panel_check.setChecked(True)
        lyrics_form.addRow("背景组件", self.lyrics_show_panel_check)

        button_row = QHBoxLayout()
        self.export_button = QPushButton("开始导出")
        self.export_button.clicked.connect(self._start_export)
        self.close_button = QPushButton("关闭")
        self.close_button.clicked.connect(self.reject)
        button_row.addStretch(1)
        button_row.addWidget(self.export_button)
        button_row.addWidget(self.close_button)

        layout.addWidget(common_group)
        layout.addWidget(self.spectrum_group)
        layout.addWidget(self.disc_group)
        layout.addWidget(self.lyrics_group)
        layout.addLayout(button_row)

    def reject(self) -> None:  # type: ignore[override]
        if self._export_thread is not None:
            self._cancel_export()
            return
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        if self._export_thread is not None:
            self._cancel_export()
            event.ignore()
            return
        super().closeEvent(event)

    def _browse_output_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "选择 PNG 序列输出文件夹",
            self.output_dir_edit.text().strip() or str(Path.cwd()),
        )
        if selected:
            self.output_dir_edit.setText(selected)

    def _on_export_type_changed(self) -> None:
        self._refresh_defaults()
        self._sync_visibility()

    def _refresh_defaults(self) -> None:
        export_type = self.export_type_combo.currentData()
        defaults = {
            "spectrum": ("spectrum", 1920, 1080),
            "disc": ("disc", 1080, 1080),
            "combo": ("combo", 1080, 1080),
            "lyrics": ("lyrics", 1600, 900),
        }
        prefix, width, height = defaults.get(export_type, ("musicm", 1920, 1080))
        self.prefix_edit.setText(prefix)
        self.width_spin.setValue(width)
        self.height_spin.setValue(height)
        self.output_dir_edit.setText(str(Path.cwd() / "exports" / prefix))

    def _sync_visibility(self) -> None:
        export_type = self.export_type_combo.currentData()
        needs_spectrum = export_type in {"spectrum", "combo"}
        needs_disc = export_type in {"disc", "combo"}
        needs_lyrics = export_type == "lyrics"
        radial = self.spectrum_layout_combo.currentData() == "radial"

        self.spectrum_group.setVisible(needs_spectrum)
        self.disc_group.setVisible(needs_disc)
        self.lyrics_group.setVisible(needs_lyrics)

        self.spectrum_length_spin.setVisible(not radial)
        self.spectrum_height_spin.setVisible(not radial)
        self.ring_inner_spin.setVisible(radial)
        self.ring_outer_spin.setVisible(radial)

        spectrum_layout = self.spectrum_group.layout()
        if spectrum_layout is not None:
            spectrum_layout.labelForField(self.spectrum_length_spin).setVisible(not radial)
            spectrum_layout.labelForField(self.spectrum_height_spin).setVisible(not radial)
            spectrum_layout.labelForField(self.ring_inner_spin).setVisible(radial)
            spectrum_layout.labelForField(self.ring_outer_spin).setVisible(radial)

    def _set_running_state(self, is_running: bool) -> None:
        for widget in [
            self.export_type_combo,
            self.width_spin,
            self.height_spin,
            self.fps_spin,
            self.parallel_workers_spin,
            self.prefix_edit,
            self.output_dir_edit,
            self.output_browse_button,
            self.spectrum_mode_combo,
            self.spectrum_layout_combo,
            self.spectrum_length_spin,
            self.spectrum_height_spin,
            self.ring_inner_spin,
            self.ring_outer_spin,
            self.disc_style_combo,
            self.disc_size_spin,
            self.lyrics_show_panel_check,
            self.export_button,
        ]:
            widget.setEnabled(not is_running)
        self.close_button.setText("请求取消" if is_running else "关闭")

    def _build_config(self) -> SequenceExportConfig:
        return SequenceExportConfig(
            export_type=str(self.export_type_combo.currentData()),
            width=self.width_spin.value(),
            height=self.height_spin.value(),
            fps=self.fps_spin.value(),
            parallel_workers=self.parallel_workers_spin.value(),
            prefix=self.prefix_edit.text().strip() or "musicm",
            output_dir=self.output_dir_edit.text().strip(),
            spectrum_mode=str(self.spectrum_mode_combo.currentData()),
            spectrum_layout=str(self.spectrum_layout_combo.currentData()),
            spectrum_length=self.spectrum_length_spin.value(),
            spectrum_height=self.spectrum_height_spin.value(),
            ring_inner_radius=self.ring_inner_spin.value(),
            ring_outer_radius=self.ring_outer_spin.value(),
            disc_style=str(self.disc_style_combo.currentData()),
            disc_size=self.disc_size_spin.value(),
            lyrics_show_panel=self.lyrics_show_panel_check.isChecked(),
        )

    def _ensure_analysis(self, export_type: str) -> AudioAnalysis | None:
        return self.analysis

    def _current_duration_ms(self, analysis: AudioAnalysis | None) -> int:
        return self.project.metadata.duration_ms or (analysis.duration_ms if analysis else 0)

    def _start_export(self) -> None:
        if self._export_thread is not None:
            return

        config = self._build_config()
        if not config.output_dir:
            QMessageBox.information(self, "提示", "请先选择输出文件夹。")
            return

        analysis = self._ensure_analysis(config.export_type)
        if config.export_type in {"spectrum", "combo"} and not self.project.audio_path:
            QMessageBox.warning(self, "缺少音频", "当前导出类型需要已加载音频。")
            return

        duration_ms = self._current_duration_ms(analysis)
        if duration_ms <= 0:
            QMessageBox.warning(self, "缺少时长", "当前项目还没有可用时长，无法导出序列。")
            return

        total_frames = config.total_frames(duration_ms)
        self._progress_dialog = QProgressDialog("正在导出 PNG 序列...", "取消", 0, total_frames, self)
        self._progress_dialog.setWindowTitle("导出中")
        self._progress_dialog.setMinimumDuration(0)
        self._progress_dialog.setValue(0)
        self._progress_dialog.canceled.connect(self._cancel_export)

        self._export_thread = QThread(self)
        self._export_worker = _SequenceExportWorker(self.project, analysis, config, duration_ms)
        self._export_worker.moveToThread(self._export_thread)
        self._export_thread.started.connect(self._export_worker.run)
        self._export_worker.progress_changed.connect(self._on_export_progress)
        self._export_worker.finished.connect(self._on_export_finished)
        self._export_worker.failed.connect(self._on_export_failed)
        self._export_worker.finished.connect(self._export_thread.quit)
        self._export_worker.failed.connect(self._export_thread.quit)
        self._export_thread.finished.connect(self._cleanup_export_thread)

        self._set_running_state(True)
        self._export_thread.start()

    @Slot()
    def _cancel_export(self) -> None:
        if self._export_worker is not None:
            self._export_worker.cancel()
        if self._progress_dialog is not None:
            self._progress_dialog.setLabelText("正在请求取消，当前帧导出后会停止...")

    @Slot(int, int, str)
    def _on_export_progress(self, done: int, total: int, output_path: str) -> None:
        if self._progress_dialog is None:
            return
        self._progress_dialog.setMaximum(total)
        self._progress_dialog.setValue(done)
        self._progress_dialog.setLabelText(
            f"正在导出第 {done}/{total} 帧\n{Path(output_path).name}"
        )

    @Slot(int, str, bool)
    def _on_export_finished(self, exported: int, output_dir: str, was_canceled: bool) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.setValue(self._progress_dialog.maximum())
            self._progress_dialog.close()
        title = "导出已取消" if was_canceled else "导出完成"
        message = (
            f"已停止导出，当前已生成 {exported} 张 PNG 到:\n{output_dir}"
            if was_canceled
            else f"已导出 {exported} 张 PNG 到:\n{output_dir}"
        )
        QMessageBox.information(self, title, message)

    @Slot(str)
    def _on_export_failed(self, error_message: str) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.close()
        QMessageBox.critical(self, "导出失败", error_message)

    @Slot()
    def _cleanup_export_thread(self) -> None:
        if self._export_worker is not None:
            self._export_worker.deleteLater()
        if self._export_thread is not None:
            self._export_thread.deleteLater()
        self._export_worker = None
        self._export_thread = None
        self._progress_dialog = None
        self._set_running_state(False)
