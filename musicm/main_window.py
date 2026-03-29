from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSlider,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from .audio_tools import AudioAnalysis, load_or_create_analysis, probe_audio
from .cropper import ImageCropDialog
from .exporting import SequenceExportDialog
from .lyrics import (
    build_timed_lyrics,
    lyrics_to_text,
    merge_lines_preserving_timing,
    parse_lyrics_json_text,
    parse_lyrics_text,
)
from .models import ProjectConfig
from .preview import DetachedPreviewWindow, PlayerPreviewWidget
from .project_store import load_project, load_session, save_project, save_session
from .timeline import LyricTimelineWidget


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MusicM - 音乐播放器与歌词校准工具")
        self.resize(1520, 920)

        self.project = ProjectConfig()
        self.project_file_path = ""
        self.analysis: AudioAnalysis | None = None
        self._pending_position_ms: int | None = None
        self._session_loading = False
        self._syncing_table = False
        self._slider_is_pressed = False

        self.audio_output = QAudioOutput()
        self.audio_output.setVolume(0.72)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.errorOccurred.connect(self._on_player_error)

        self.preview_timer = QTimer(self)
        self.preview_timer.setInterval(33)
        self.preview_timer.timeout.connect(self._tick_preview)
        self.preview_timer.start()

        self._build_ui()
        self.detached_preview_window = DetachedPreviewWindow(self)
        self.installEventFilter(self)
        self._load_session_state()
        self._sync_form_from_project()
        self._try_load_demo_assets()
        self._sync_previews()

    def _build_ui(self) -> None:
        root = QWidget(self)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(12, 12, 12, 12)

        splitter = QSplitter(Qt.Horizontal, root)
        splitter.setChildrenCollapsible(False)

        controls = self._build_controls_panel()
        self.preview = PlayerPreviewWidget()

        splitter.addWidget(controls)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([510, 990])

        root_layout.addWidget(splitter)
        self.setCentralWidget(root)

        status = QStatusBar(self)
        status.showMessage("就绪")
        self.setStatusBar(status)

    def _build_controls_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.tab_widget = QTabWidget(panel)
        self.tab_widget.addTab(self._build_project_tab(), "项目")
        self.tab_widget.addTab(self._build_lyrics_tab(), "歌词")

        layout.addWidget(self.tab_widget, 1)
        layout.addWidget(self._build_transport_panel(), 0)
        return panel

    def _build_project_tab(self) -> QWidget:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(10)

        files_group = QGroupBox("素材")
        files_layout = QGridLayout(files_group)
        files_layout.setColumnStretch(1, 1)

        self.audio_path_edit = QLineEdit()
        self.audio_browse_button = QPushButton("选择音乐")
        self.audio_browse_button.clicked.connect(self._browse_audio)
        self.analyze_button = QPushButton("分析频谱")
        self.analyze_button.clicked.connect(self._analyze_current_audio)

        self.lyrics_path_edit = QLineEdit()
        self.lyrics_browse_button = QPushButton("选择歌词")
        self.lyrics_browse_button.clicked.connect(self._browse_lyrics)

        self.cover_path_edit = QLineEdit()
        self.cover_browse_button = QPushButton("选择封面")
        self.cover_browse_button.clicked.connect(self._browse_cover)

        self.background_path_edit = QLineEdit()
        self.background_browse_button = QPushButton("选择背景")
        self.background_browse_button.clicked.connect(self._browse_background)

        files_layout.addWidget(QLabel("音乐文件"), 0, 0)
        files_layout.addWidget(self.audio_path_edit, 0, 1)
        files_layout.addWidget(self.audio_browse_button, 0, 2)
        files_layout.addWidget(self.analyze_button, 0, 3)

        files_layout.addWidget(QLabel("歌词文件"), 1, 0)
        files_layout.addWidget(self.lyrics_path_edit, 1, 1)
        files_layout.addWidget(self.lyrics_browse_button, 1, 2, 1, 2)

        files_layout.addWidget(QLabel("封面图片"), 2, 0)
        files_layout.addWidget(self.cover_path_edit, 2, 1)
        files_layout.addWidget(self.cover_browse_button, 2, 2, 1, 2)

        files_layout.addWidget(QLabel("背景图片"), 3, 0)
        files_layout.addWidget(self.background_path_edit, 3, 1)
        files_layout.addWidget(self.background_browse_button, 3, 2, 1, 2)

        info_group = QGroupBox("歌曲信息")
        info_layout = QFormLayout(info_group)
        self.title_edit = QLineEdit()
        self.artist_edit = QLineEdit()
        self.aspect_ratio_combo = QComboBox()
        self.aspect_ratio_combo.addItems(["16:9", "4:3"])
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Cinematic Vinyl"])
        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("可填写歌曲简介、字幕说明、视频气氛描述等多行文本。")
        self.description_edit.setMinimumHeight(110)
        self.lyric_panel_height_spin = QSpinBox()
        self.lyric_panel_height_spin.setRange(45, 100)
        self.lyric_panel_height_spin.setSuffix("%")
        self.lyric_panel_height_spin.setValue(76)
        self.lyric_wrap_width_spin = QSpinBox()
        self.lyric_wrap_width_spin.setRange(40, 100)
        self.lyric_wrap_width_spin.setSuffix("%")
        self.lyric_wrap_width_spin.setValue(66)
        self.lyric_vertical_trim_spin = QSpinBox()
        self.lyric_vertical_trim_spin.setRange(0, 180)
        self.lyric_vertical_trim_spin.setSuffix(" px")
        self.lyric_vertical_trim_spin.setValue(50)

        info_layout.addRow("歌曲名", self.title_edit)
        info_layout.addRow("歌手", self.artist_edit)
        info_layout.addRow("画面比例", self.aspect_ratio_combo)
        info_layout.addRow("播放样式", self.theme_combo)
        info_layout.addRow("歌词可见高度", self.lyric_panel_height_spin)
        info_layout.addRow("歌词换行宽度", self.lyric_wrap_width_spin)
        info_layout.addRow("歌词上下收边", self.lyric_vertical_trim_spin)
        info_layout.addRow("附加说明", self.description_edit)

        self.metadata_label = QLabel("尚未加载音频。")
        self.metadata_label.setWordWrap(True)
        info_layout.addRow("音频数据", self.metadata_label)

        action_group = QGroupBox("项目操作")
        action_layout = QHBoxLayout(action_group)
        self.save_project_button = QPushButton("保存项目")
        self.save_project_button.clicked.connect(self._save_project)
        self.load_project_button = QPushButton("打开项目")
        self.load_project_button.clicked.connect(self._open_project)
        self.export_lyrics_button = QPushButton("导出歌词 JSON")
        self.export_lyrics_button.clicked.connect(self._export_timed_lyrics)
        self.export_sequence_button = QPushButton("PNG 序列导出")
        self.export_sequence_button.clicked.connect(self._open_sequence_export_dialog)
        self.popout_preview_button = QPushButton("独立预览")
        self.popout_preview_button.clicked.connect(self._toggle_detached_preview)
        action_layout.addWidget(self.save_project_button)
        action_layout.addWidget(self.load_project_button)
        action_layout.addWidget(self.export_lyrics_button)
        action_layout.addWidget(self.export_sequence_button)
        action_layout.addWidget(self.popout_preview_button)

        self.title_edit.textChanged.connect(self._sync_project_from_form)
        self.artist_edit.textChanged.connect(self._sync_project_from_form)
        self.description_edit.textChanged.connect(self._sync_project_from_form)
        self.aspect_ratio_combo.currentTextChanged.connect(self._sync_project_from_form)
        self.theme_combo.currentTextChanged.connect(self._sync_project_from_form)
        self.lyric_panel_height_spin.valueChanged.connect(self._sync_project_from_form)
        self.lyric_wrap_width_spin.valueChanged.connect(self._sync_project_from_form)
        self.lyric_vertical_trim_spin.valueChanged.connect(self._sync_project_from_form)
        self.audio_path_edit.textChanged.connect(self._sync_project_from_form)
        self.lyrics_path_edit.textChanged.connect(self._sync_project_from_form)
        self.cover_path_edit.textChanged.connect(self._sync_project_from_form)
        self.background_path_edit.textChanged.connect(self._sync_project_from_form)

        outer.addWidget(files_group)
        outer.addWidget(info_group)
        outer.addWidget(action_group)
        outer.addStretch(1)
        return tab

    def _build_lyrics_tab(self) -> QWidget:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(10)

        raw_group = QGroupBox("原始歌词")
        raw_layout = QVBoxLayout(raw_group)
        self.lyrics_text_edit = QPlainTextEdit()
        self.lyrics_text_edit.setPlaceholderText("txt 歌词会按行切分；也可以直接在这里编辑。")
        raw_layout.addWidget(self.lyrics_text_edit)

        raw_buttons = QHBoxLayout()
        self.apply_lyrics_button = QPushButton("应用到校准表")
        self.apply_lyrics_button.clicked.connect(self._apply_lyrics_text)
        self.reload_lyrics_button = QPushButton("从文件重载")
        self.reload_lyrics_button.clicked.connect(self._reload_lyrics_file)
        raw_buttons.addWidget(self.apply_lyrics_button)
        raw_buttons.addWidget(self.reload_lyrics_button)
        raw_layout.addLayout(raw_buttons)

        calibration_group = QGroupBox("歌词校准")
        calibration_layout = QVBoxLayout(calibration_group)

        tools_layout = QHBoxLayout()
        self.calibration_checkbox = QCheckBox("校准模式")
        self.mark_button = QPushButton("打点当前行 [Space]")
        self.mark_button.clicked.connect(self._mark_current_line)
        self.prev_line_button = QPushButton("上一行")
        self.prev_line_button.clicked.connect(lambda: self._move_current_row(-1))
        self.next_line_button = QPushButton("下一行")
        self.next_line_button.clicked.connect(lambda: self._move_current_row(1))
        self.nudge_back_button = QPushButton("-50ms")
        self.nudge_back_button.clicked.connect(lambda: self._nudge_current_line(-50))
        self.nudge_forward_button = QPushButton("+50ms")
        self.nudge_forward_button.clicked.connect(lambda: self._nudge_current_line(50))
        self.clear_time_button = QPushButton("清除当前时间")
        self.clear_time_button.clicked.connect(self._clear_current_line_time)

        for widget in [
            self.calibration_checkbox,
            self.mark_button,
            self.prev_line_button,
            self.next_line_button,
            self.nudge_back_button,
            self.nudge_forward_button,
            self.clear_time_button,
        ]:
            tools_layout.addWidget(widget)

        self.lyric_table = QTableWidget(0, 3, self)
        self.lyric_table.setHorizontalHeaderLabels(["行", "时间 (ms)", "歌词"])
        self.lyric_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.lyric_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.lyric_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.lyric_table.verticalHeader().setVisible(False)
        self.lyric_table.itemChanged.connect(self._on_table_item_changed)
        self.lyric_table.itemSelectionChanged.connect(self._on_table_selection_changed)

        self.timeline_widget = LyricTimelineWidget(self)
        self.timeline_widget.rowSelected.connect(self._on_timeline_row_selected)
        self.timeline_widget.timestampChanged.connect(self._on_timeline_timestamp_changed)
        self.timeline_widget.seekRequested.connect(self._on_timeline_seek_requested)

        calibration_layout.addLayout(tools_layout)
        calibration_layout.addWidget(self.lyric_table)
        calibration_layout.addWidget(self.timeline_widget)

        self.calibration_hint = QLabel("勾选校准模式后，播放时按空格会为当前选中行写入时间并自动跳到下一行。")
        self.calibration_hint.setWordWrap(True)
        calibration_layout.addWidget(self.calibration_hint)

        outer.addWidget(raw_group, 1)
        outer.addWidget(calibration_group, 2)
        return tab

    def _build_transport_panel(self) -> QWidget:
        panel = QGroupBox("播放控制")
        layout = QVBoxLayout(panel)

        controls = QHBoxLayout()
        self.play_button = QPushButton("播放")
        self.play_button.clicked.connect(self._toggle_playback)
        self.stop_button = QPushButton("停止")
        self.stop_button.clicked.connect(self._stop_playback)
        self.time_label = QLabel("00:00 / 00:00")
        controls.addWidget(self.play_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.time_label)
        controls.addStretch(1)

        self.position_slider = QSlider(Qt.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderPressed.connect(self._on_slider_pressed)
        self.position_slider.sliderReleased.connect(self._on_slider_released)
        self.position_slider.sliderMoved.connect(self._on_slider_moved)

        layout.addLayout(controls)
        layout.addWidget(self.position_slider)
        return panel

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space:
            if self._focus_is_text_input():
                return super().eventFilter(watched, event)
            if self.calibration_checkbox.isChecked():
                self._mark_current_line()
            else:
                self._toggle_playback()
            return True
        return super().eventFilter(watched, event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._sync_project_from_form()
        self._save_session_state()
        super().closeEvent(event)

    def _focus_is_text_input(self) -> bool:
        widget = QApplication.focusWidget()
        return isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit))

    def _browse_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择音乐文件",
            self.audio_path_edit.text() or str(Path.cwd()),
            "Audio Files (*.mp3 *.wav *.flac *.m4a *.aac *.ogg);;All Files (*)",
        )
        if path:
            self.audio_path_edit.setText(path)
            self._load_audio(path, run_analysis=True)

    def _browse_lyrics(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择歌词文件",
            self.lyrics_path_edit.text() or str(Path.cwd()),
            "Lyrics Files (*.txt *.json);;Text Files (*.txt);;JSON Files (*.json);;All Files (*)",
        )
        if path:
            self.lyrics_path_edit.setText(path)
            self._load_lyrics_file(path)

    def _browse_cover(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择封面图片",
            self.cover_path_edit.text() or str(Path.cwd()),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)",
        )
        if path:
            cropped = self._crop_image_to_temp(
                path,
                image_kind="cover",
                aspect_ratio=1.0,
                output_size=QSize(1200, 1200),
                dialog_title="裁剪封面图片",
            )
            if cropped:
                self.cover_path_edit.setText(cropped)
                self._sync_project_from_form()

    def _browse_background(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择背景图片",
            self.background_path_edit.text() or str(Path.cwd()),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)",
        )
        if path:
            aspect_ratio = self._aspect_ratio_value()
            output_size = QSize(1920, 1080) if self.project.aspect_ratio == "16:9" else QSize(1440, 1080)
            cropped = self._crop_image_to_temp(
                path,
                image_kind="background",
                aspect_ratio=aspect_ratio,
                output_size=output_size,
                dialog_title="裁剪背景图片",
            )
            if cropped:
                self.background_path_edit.setText(cropped)
                self._sync_project_from_form()

    def _load_audio(self, path: str, *, run_analysis: bool) -> None:
        try:
            metadata = probe_audio(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "音频读取失败", str(exc))
            return

        self.project.audio_path = path
        self.project.metadata = metadata
        if not self.title_edit.text().strip():
            self.title_edit.setText(metadata.title or Path(path).stem)
        if not self.artist_edit.text().strip():
            self.artist_edit.setText(metadata.artist or "Unknown Artist")
        self.player.stop()
        self._pending_position_ms = None
        self.player.setSource(QUrl.fromLocalFile(path))
        self._refresh_metadata_label()
        self._sync_project_from_form()

        if run_analysis:
            self._analyze_current_audio()

    def _analyze_current_audio(self) -> None:
        audio_path = self.audio_path_edit.text().strip()
        if not audio_path:
            QMessageBox.information(self, "提示", "请先选择音乐文件。")
            return

        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.statusBar().showMessage("正在分析音频与频谱...")
            self.analysis = load_or_create_analysis(
                audio_path,
                Path.cwd() / ".musicm_cache",
            )
            if not self.project.metadata.duration_ms:
                self.project.metadata.duration_ms = self.analysis.duration_ms
            self._refresh_metadata_label()
            self._sync_preview_analysis()
            self._refresh_timeline()
            self.statusBar().showMessage("频谱分析完成", 4000)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "频谱分析失败", str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def _load_lyrics_file(self, path: str) -> None:
        try:
            content, lyrics = self._read_lyrics_source(path)
        except OSError as exc:
            QMessageBox.critical(self, "歌词读取失败", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "歌词读取失败", str(exc))
            return

        self.project.lyrics_path = path
        self.project.lyrics = lyrics
        self.lyrics_text_edit.setPlainText(content)
        self._rebuild_lyric_table()
        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()
        self.statusBar().showMessage("歌词已加载", 3000)

    def _reload_lyrics_file(self) -> None:
        path = self.lyrics_path_edit.text().strip()
        if not path:
            QMessageBox.information(self, "提示", "请先选择歌词文件。")
            return
        self._load_lyrics_file(path)

    def _apply_lyrics_text(self) -> None:
        new_lines = parse_lyrics_text(self.lyrics_text_edit.toPlainText())
        self.project.lyrics = merge_lines_preserving_timing(new_lines, self.project.lyrics)
        self._rebuild_lyric_table()
        self._refresh_timeline()
        self._sync_preview_project()
        self.statusBar().showMessage(f"已载入 {len(self.project.lyrics)} 行歌词", 3000)

    def _rebuild_lyric_table(self) -> None:
        self._syncing_table = True
        try:
            self.lyric_table.setRowCount(len(self.project.lyrics))
            for row, line in enumerate(self.project.lyrics):
                index_item = QTableWidgetItem(str(row + 1))
                index_item.setFlags(index_item.flags() & ~Qt.ItemIsEditable)
                time_item = QTableWidgetItem("" if line.start_ms is None else str(line.start_ms))
                text_item = QTableWidgetItem(line.text)
                self.lyric_table.setItem(row, 0, index_item)
                self.lyric_table.setItem(row, 1, time_item)
                self.lyric_table.setItem(row, 2, text_item)
        finally:
            self._syncing_table = False

        if self.project.lyrics and self.lyric_table.currentRow() < 0:
            self.lyric_table.selectRow(0)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing_table:
            return

        row = item.row()
        if not (0 <= row < len(self.project.lyrics)):
            return

        line = self.project.lyrics[row]
        if item.column() == 1:
            raw = item.text().strip()
            if not raw:
                line.start_ms = None
            else:
                try:
                    line.start_ms = max(0, int(float(raw)))
                except ValueError:
                    line.start_ms = None
                    blocker = QSignalBlocker(self.lyric_table)
                    self.lyric_table.item(row, 1).setText("")
                    del blocker
        elif item.column() == 2:
            line.text = item.text().strip()

        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()

    def _mark_current_line(self) -> None:
        row = self._ensure_current_row()
        if row < 0:
            return

        position = int(self.player.position())
        self.project.lyrics[row].start_ms = position
        blocker = QSignalBlocker(self.lyric_table)
        self.lyric_table.item(row, 1).setText(str(position))
        del blocker
        self._move_current_row(1)
        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()

    def _move_current_row(self, delta: int) -> None:
        if not self.project.lyrics:
            return
        row = self._ensure_current_row()
        row = max(0, min(len(self.project.lyrics) - 1, row + delta))
        self.lyric_table.selectRow(row)

    def _nudge_current_line(self, delta_ms: int) -> None:
        row = self._ensure_current_row()
        if row < 0:
            return
        current = self.project.lyrics[row].start_ms or 0
        updated = max(0, current + delta_ms)
        self.project.lyrics[row].start_ms = updated
        blocker = QSignalBlocker(self.lyric_table)
        self.lyric_table.item(row, 1).setText(str(updated))
        del blocker
        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()

    def _clear_current_line_time(self) -> None:
        row = self._ensure_current_row()
        if row < 0:
            return
        self.project.lyrics[row].start_ms = None
        blocker = QSignalBlocker(self.lyric_table)
        self.lyric_table.item(row, 1).setText("")
        del blocker
        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()

    def _ensure_current_row(self) -> int:
        if not self.project.lyrics:
            QMessageBox.information(self, "提示", "请先导入歌词。")
            return -1
        row = self.lyric_table.currentRow()
        if row < 0:
            row = 0
            self.lyric_table.selectRow(0)
        return row

    def _on_table_selection_changed(self) -> None:
        row = self.lyric_table.currentRow()
        self.timeline_widget.set_selected_row(row)

    def _on_timeline_row_selected(self, row: int) -> None:
        if 0 <= row < len(self.project.lyrics):
            self.lyric_table.selectRow(row)
            item = self.lyric_table.item(row, 2) or self.lyric_table.item(row, 1)
            if item is not None:
                self.lyric_table.scrollToItem(item)

    def _on_timeline_timestamp_changed(self, row: int, timestamp_ms: int) -> None:
        if not (0 <= row < len(self.project.lyrics)):
            return
        self.project.lyrics[row].start_ms = max(0, int(timestamp_ms))
        blocker = QSignalBlocker(self.lyric_table)
        self.lyric_table.item(row, 1).setText(str(self.project.lyrics[row].start_ms))
        del blocker
        self.timeline_widget.set_selected_row(row)
        self._refresh_timeline()
        self._sync_preview_project()
        self._save_session_state()

    def _on_timeline_seek_requested(self, position_ms: int) -> None:
        target = max(0, int(position_ms))
        self._ensure_player_source(target_position_ms=target)
        if self.player.source().toLocalFile() == self.audio_path_edit.text().strip():
            self._set_player_position(target)
        self._sync_preview_position(target)
        self.timeline_widget.set_position(target)

    def _toggle_detached_preview(self) -> None:
        if self.detached_preview_window.isVisible():
            self.detached_preview_window.hide()
            return
        self._sync_previews()
        self.detached_preview_window.show()
        self.detached_preview_window.raise_()
        self.detached_preview_window.activateWindow()

    def _toggle_playback(self) -> None:
        if not self.audio_path_edit.text().strip():
            QMessageBox.information(self, "提示", "请先选择音乐文件。")
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.play_button.setText("播放")
        else:
            self._ensure_player_source(target_position_ms=self.position_slider.value())
            self.player.play()
            self.play_button.setText("暂停")

    def _stop_playback(self) -> None:
        self.player.stop()
        self.play_button.setText("播放")

    def _on_position_changed(self, position: int) -> None:
        if not self._slider_is_pressed:
            blocker = QSignalBlocker(self.position_slider)
            self.position_slider.setValue(position)
            del blocker
        self.time_label.setText(
            f"{self._format_time(position)} / {self._format_time(self.player.duration())}"
        )
        self._sync_preview_position(position)
        self.timeline_widget.set_position(position)

    def _on_duration_changed(self, duration: int) -> None:
        blocker = QSignalBlocker(self.position_slider)
        self.position_slider.setRange(0, max(0, duration))
        del blocker
        if duration:
            self.project.metadata.duration_ms = duration
            self._refresh_metadata_label()

    def _on_media_status_changed(self, status) -> None:
        if self._pending_position_ms is None:
            return
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            target = self._pending_position_ms
            self._pending_position_ms = None
            self._set_player_position(target)

    def _on_playback_state_changed(self, state) -> None:
        is_playing = state == QMediaPlayer.PlayingState
        self.play_button.setText("暂停" if is_playing else "播放")
        self._sync_preview_play_state()

    def _on_player_error(self, error) -> None:
        if error == QMediaPlayer.NoError:
            return
        self.statusBar().showMessage(self.player.errorString(), 5000)

    def _on_slider_pressed(self) -> None:
        self._slider_is_pressed = True

    def _on_slider_released(self) -> None:
        self._slider_is_pressed = False
        target = self.position_slider.value()
        self._ensure_player_source(target_position_ms=target)
        if self.player.source().toLocalFile() == self.audio_path_edit.text().strip():
            self._set_player_position(target)

    def _on_slider_moved(self, value: int) -> None:
        self.time_label.setText(
            f"{self._format_time(value)} / {self._format_time(self.player.duration())}"
        )
        self._sync_preview_position(value)
        self.timeline_widget.set_position(value)

    def _tick_preview(self) -> None:
        position = int(self.player.position())
        self._sync_preview_position(position)
        self.timeline_widget.set_position(position)

    def _sync_project_from_form(self) -> None:
        self.project.audio_path = self.audio_path_edit.text().strip()
        self.project.lyrics_path = self.lyrics_path_edit.text().strip()
        self.project.cover_path = self.cover_path_edit.text().strip()
        self.project.background_path = self.background_path_edit.text().strip()
        self.project.title = self.title_edit.text().strip()
        self.project.artist = self.artist_edit.text().strip()
        self.project.description = self.description_edit.toPlainText()
        self.project.aspect_ratio = self.aspect_ratio_combo.currentText()
        self.project.theme = self.theme_combo.currentText()
        self.project.lyric_panel_height_percent = self.lyric_panel_height_spin.value()
        self.project.lyric_wrap_width_percent = self.lyric_wrap_width_spin.value()
        self.project.lyric_vertical_trim_px = self.lyric_vertical_trim_spin.value()
        self._sync_preview_project()
        self._save_session_state()

    def _sync_form_from_project(self) -> None:
        blockers = [
            QSignalBlocker(self.audio_path_edit),
            QSignalBlocker(self.lyrics_path_edit),
            QSignalBlocker(self.cover_path_edit),
            QSignalBlocker(self.background_path_edit),
            QSignalBlocker(self.title_edit),
            QSignalBlocker(self.artist_edit),
            QSignalBlocker(self.description_edit),
            QSignalBlocker(self.aspect_ratio_combo),
            QSignalBlocker(self.theme_combo),
            QSignalBlocker(self.lyric_panel_height_spin),
            QSignalBlocker(self.lyric_wrap_width_spin),
            QSignalBlocker(self.lyric_vertical_trim_spin),
        ]

        self.audio_path_edit.setText(self.project.audio_path)
        self.lyrics_path_edit.setText(self.project.lyrics_path)
        self.cover_path_edit.setText(self.project.cover_path)
        self.background_path_edit.setText(self.project.background_path)
        self.title_edit.setText(self.project.title)
        self.artist_edit.setText(self.project.artist)
        self.description_edit.setPlainText(self.project.description)
        self.aspect_ratio_combo.setCurrentText(self.project.aspect_ratio or "16:9")
        self.theme_combo.setCurrentText(self.project.theme or "Cinematic Vinyl")
        self.lyric_panel_height_spin.setValue(self.project.lyric_panel_height_percent or 76)
        self.lyric_wrap_width_spin.setValue(self.project.lyric_wrap_width_percent or 66)
        self.lyric_vertical_trim_spin.setValue(self.project.lyric_vertical_trim_px)

        del blockers
        self._refresh_metadata_label()
        self.lyrics_text_edit.setPlainText(lyrics_to_text(self.project.lyrics))
        self._rebuild_lyric_table()
        self._refresh_timeline()
        self._sync_preview_project()

    def _refresh_metadata_label(self) -> None:
        meta = self.project.metadata
        if not meta.duration_ms and not meta.sample_rate and not meta.channels:
            self.metadata_label.setText("尚未加载音频。")
            return

        parts = [
            f"时长: {self._format_time(meta.duration_ms)}",
            f"采样率: {meta.sample_rate} Hz" if meta.sample_rate else "",
            f"声道: {meta.channels}" if meta.channels else "",
            f"码率: {meta.bitrate_kbps} kbps" if meta.bitrate_kbps else "",
            f"格式: {meta.format_name}" if meta.format_name else "",
            f"缓存频谱: {Path(self.analysis.cache_path).name}" if self.analysis and self.analysis.cache_path else "",
        ]
        self.metadata_label.setText(" | ".join([part for part in parts if part]))

    def _save_project(self) -> None:
        self._sync_project_from_form()
        suggested = self.project_file_path or str(Path.cwd() / "project.musicm.json")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存项目",
            suggested,
            "MusicM Project (*.musicm.json);;JSON Files (*.json)",
        )
        if not path:
            return

        try:
            save_project(self.project, path)
            self.project_file_path = path
            self._save_session_state()
            self.statusBar().showMessage("项目已保存", 4000)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开项目",
            self.project_file_path or str(Path.cwd()),
            "MusicM Project (*.musicm.json);;JSON Files (*.json)",
        )
        if not path:
            return

        try:
            self.project = load_project(path)
            self.project_file_path = path
            self._sync_form_from_project()

            if self.project.audio_path and Path(self.project.audio_path).exists():
                self.player.stop()
                self.player.setSource(QUrl.fromLocalFile(self.project.audio_path))
                self.analysis = load_or_create_analysis(
                    self.project.audio_path,
                    Path.cwd() / ".musicm_cache",
                )
            else:
                self.analysis = None

            self._sync_preview_analysis()
            self._refresh_timeline()
            self._save_session_state()
            self.statusBar().showMessage("项目已打开", 4000)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "打开失败", str(exc))

    def _export_timed_lyrics(self) -> None:
        self._sync_project_from_form()
        payload = build_timed_lyrics(
            self.project.lyrics,
            self.project.metadata.duration_ms or self.player.duration(),
        )
        if not payload:
            QMessageBox.information(self, "提示", "当前还没有可导出的时间歌词。")
            return

        default_path = Path.cwd() / "lyrics_timed.json"
        if self.project.audio_path:
            default_path = Path(self.project.audio_path).with_suffix(".lyrics.json")

        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出歌词 JSON",
            str(default_path),
            "JSON Files (*.json)",
        )
        if not path:
            return

        try:
            Path(path).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.statusBar().showMessage("歌词 JSON 已导出", 4000)
        except OSError as exc:
            QMessageBox.critical(self, "导出失败", str(exc))

    def _open_sequence_export_dialog(self) -> None:
        self._sync_project_from_form()
        dialog = SequenceExportDialog(self.project, self.analysis, self)
        dialog.exec()

    def _format_time(self, value_ms: int) -> str:
        total_seconds = max(0, int(value_ms // 1000))
        minutes, seconds = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def _try_load_demo_assets(self) -> None:
        root = Path.cwd()
        music_candidates = sorted((root / "resource" / "musics").glob("*/*.mp3"))
        if not music_candidates:
            return

        background_candidates = list((root / "resource" / "background").glob("*"))
        audio_path = str(music_candidates[0])
        if not self.project.audio_path:
            self.audio_path_edit.setText(audio_path)
            self._load_audio(audio_path, run_analysis=True)

        if background_candidates and not self.project.background_path:
            self.background_path_edit.setText(str(background_candidates[0]))

        self._sync_project_from_form()

    def _session_file(self) -> Path:
        return Path.cwd() / ".musicm_session.json"

    def _load_session_state(self) -> None:
        session_file = self._session_file()
        if not session_file.exists():
            return

        try:
            self._session_loading = True
            self.project, self.project_file_path = load_session(session_file)
            self.analysis = None
            if self.project.audio_path and Path(self.project.audio_path).exists():
                self.player.stop()
                self.player.setSource(QUrl.fromLocalFile(self.project.audio_path))
                try:
                    self.analysis = load_or_create_analysis(
                        self.project.audio_path,
                        Path.cwd() / ".musicm_cache",
                    )
                except Exception:
                    self.analysis = None
            lyrics_path = self._resolve_existing_path(self.project.lyrics_path)
            if lyrics_path:
                try:
                    content, lyrics = self._read_lyrics_source(lyrics_path)
                    self.project.lyrics_path = lyrics_path
                    self.project.lyrics = lyrics
                except Exception:
                    pass
        except Exception:
            self.project = ProjectConfig()
            self.project_file_path = ""
            self.analysis = None
        finally:
            self._session_loading = False

    def _save_session_state(self) -> None:
        if self._session_loading:
            return
        try:
            save_session(
                self.project,
                self._session_file(),
                project_file_path=self.project_file_path,
            )
        except OSError:
            pass

    def _resolve_existing_path(self, raw_path: str) -> str:
        if not raw_path:
            return ""
        candidate = Path(raw_path)
        if candidate.exists():
            return str(candidate)
        candidate = Path.cwd() / raw_path
        if candidate.exists():
            return str(candidate)
        return ""

    def _read_lyrics_source(self, path: str) -> tuple[str, list]:
        source_path = Path(path)
        last_error: Exception | None = None
        for encoding in ("utf-8", "utf-8-sig", "gb18030"):
            try:
                content = source_path.read_text(encoding=encoding)
                break
            except UnicodeDecodeError as exc:
                last_error = exc
        else:
            if last_error:
                raise last_error
            raise OSError(f"无法读取歌词文件: {path}")

        if source_path.suffix.lower() == ".json":
            lyrics = parse_lyrics_json_text(content)
            return lyrics_to_text(lyrics), lyrics

        lyrics = parse_lyrics_text(content)
        return content, lyrics

    def _ensure_player_source(self, *, target_position_ms: int | None = None) -> None:
        audio_path = self.audio_path_edit.text().strip()
        if not audio_path:
            return
        current_source = self.player.source().toLocalFile()
        if current_source != audio_path:
            self._pending_position_ms = target_position_ms
            self.player.setSource(QUrl.fromLocalFile(audio_path))
        elif target_position_ms is not None:
            self._set_player_position(target_position_ms)

    def _set_player_position(self, target_position_ms: int) -> None:
        self.player.setPosition(target_position_ms)
        QTimer.singleShot(0, lambda value=target_position_ms: self.player.setPosition(value))

    def _aspect_ratio_value(self) -> float:
        return 16.0 / 9.0 if self.aspect_ratio_combo.currentText() == "16:9" else 4.0 / 3.0

    def _temp_image_dir(self) -> Path:
        path = Path.cwd() / ".musicm_temp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _crop_image_to_temp(
        self,
        source_path: str,
        *,
        image_kind: str,
        aspect_ratio: float,
        output_size: QSize,
        dialog_title: str,
    ) -> str | None:
        try:
            dialog = ImageCropDialog(
                source_path,
                aspect_ratio=aspect_ratio,
                output_size=output_size,
                title=dialog_title,
                parent=self,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "图片加载失败", str(exc))
            return None

        if dialog.exec() != QDialog.Accepted:
            return None

        source = Path(source_path)
        current_ratio = self.aspect_ratio_combo.currentText().replace(":", "x")
        suffix = "cover" if image_kind == "cover" else f"bg_{current_ratio}"
        output_path = self._temp_image_dir() / f"{source.stem}_{suffix}.png"
        try:
            saved = dialog.save_to(output_path)
            self.statusBar().showMessage(f"{image_kind} 裁剪图已生成", 3000)
            return saved
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "裁剪保存失败", str(exc))
            return None

    def _current_duration_ms(self) -> int:
        return (
            self.project.metadata.duration_ms
            or (self.analysis.duration_ms if self.analysis else 0)
            or self.player.duration()
        )

    def _preview_widgets(self) -> list[PlayerPreviewWidget]:
        return [self.preview, self.detached_preview_window.preview_widget]

    def _sync_preview_project(self) -> None:
        for widget in self._preview_widgets():
            widget.set_project(self.project)

    def _sync_preview_analysis(self) -> None:
        for widget in self._preview_widgets():
            widget.set_analysis(self.analysis)

    def _sync_preview_position(self, position: int) -> None:
        for widget in self._preview_widgets():
            widget.set_position(position)

    def _sync_preview_play_state(self) -> None:
        is_playing = self.player.playbackState() == QMediaPlayer.PlayingState
        for widget in self._preview_widgets():
            widget.set_playing(is_playing)

    def _sync_previews(self) -> None:
        self._sync_preview_project()
        self._sync_preview_analysis()
        self._sync_preview_position(int(self.player.position()))
        self._sync_preview_play_state()

    def _refresh_timeline(self) -> None:
        self.timeline_widget.set_data(self.project.lyrics, self._current_duration_ms())
        self.timeline_widget.set_position(int(self.player.position()))
        self.timeline_widget.set_selected_row(self.lyric_table.currentRow())
