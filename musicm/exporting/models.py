from __future__ import annotations

import os
from dataclasses import dataclass


def available_parallel_workers() -> int:
    return max(1, os.cpu_count() or 1)


@dataclass(slots=True)
class SequenceExportConfig:
    export_type: str = "spectrum"
    width: int = 1920
    height: int = 1080
    fps: int = 30
    parallel_workers: int = 0
    prefix: str = "musicm"
    output_dir: str = ""
    spectrum_mode: str = "bars"
    spectrum_layout: str = "horizontal"
    spectrum_length: int = 1440
    spectrum_height: int = 420
    ring_inner_radius: int = 240
    ring_outer_radius: int = 360
    disc_style: str = "perspective"
    disc_size: int = 700
    lyrics_show_panel: bool = True

    def total_frames(self, duration_ms: int) -> int:
        if duration_ms <= 0 or self.fps <= 0:
            return 1
        return max(1, int(((duration_ms / 1000.0) * self.fps) + 0.9999))

    def frame_time_ms(self, frame_index: int) -> int:
        if self.fps <= 0:
            return 0
        return int(round((frame_index / self.fps) * 1000.0))

    def resolved_parallel_workers(self) -> int:
        if self.parallel_workers <= 0:
            return available_parallel_workers()
        return max(1, self.parallel_workers)
