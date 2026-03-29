from __future__ import annotations

from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from pathlib import Path
import threading
from typing import Callable

from ..audio_tools import AudioAnalysis
from ..models import ProjectConfig
from .models import SequenceExportConfig
from .renderers import SequenceFrameRenderer


def export_png_sequence(
    renderer: SequenceFrameRenderer,
    config: SequenceExportConfig,
    *,
    duration_ms: int,
    progress_callback: Callable[[int, int, Path], bool] | None = None,
) -> int:
    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    total_frames = config.total_frames(duration_ms)
    digits = max(6, len(str(total_frames)))
    exported = 0

    for frame_index in range(total_frames):
        position_ms = min(duration_ms, config.frame_time_ms(frame_index))
        image = renderer.render_frame(config, position_ms)
        output_path = output_dir / f"{config.prefix}_{frame_index + 1:0{digits}d}.png"
        if not image.save(str(output_path), "PNG"):
            raise OSError(f"无法写入 PNG 文件: {output_path}")
        exported += 1

        if progress_callback and not progress_callback(exported, total_frames, output_path):
            break

    return exported


def export_png_sequence_parallel(
    project: ProjectConfig,
    analysis: AudioAnalysis | None,
    config: SequenceExportConfig,
    *,
    duration_ms: int,
    progress_callback: Callable[[int, int, Path], bool] | None = None,
    cancel_event: threading.Event | None = None,
) -> int:
    worker_count = config.resolved_parallel_workers()
    if worker_count <= 1:
        renderer = SequenceFrameRenderer(project, analysis)
        return export_png_sequence(
            renderer,
            config,
            duration_ms=duration_ms,
            progress_callback=progress_callback,
        )

    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    total_frames = config.total_frames(duration_ms)
    digits = max(6, len(str(total_frames)))
    chunk_size = max(1, total_frames // max(worker_count * 4, 1))
    chunks = [
        (start, min(start + chunk_size, total_frames))
        for start in range(0, total_frames, chunk_size)
    ]

    progress_lock = threading.Lock()
    exported_counter = {"value": 0}
    stop_event = cancel_event or threading.Event()

    def process_chunk(start_frame: int, end_frame: int) -> int:
        renderer = SequenceFrameRenderer(project, analysis)
        local_exported = 0
        for frame_index in range(start_frame, end_frame):
            if stop_event.is_set():
                break

            position_ms = min(duration_ms, config.frame_time_ms(frame_index))
            image = renderer.render_frame(config, position_ms)
            output_path = output_dir / f"{config.prefix}_{frame_index + 1:0{digits}d}.png"
            if not image.save(str(output_path), "PNG"):
                raise OSError(f"无法写入 PNG 文件: {output_path}")
            local_exported += 1

            with progress_lock:
                exported_counter["value"] += 1
                exported_now = exported_counter["value"]

            if progress_callback and not progress_callback(exported_now, total_frames, output_path):
                stop_event.set()
                break

        return local_exported

    futures = []
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="musicm-export") as executor:
        for start_frame, end_frame in chunks:
            futures.append(executor.submit(process_chunk, start_frame, end_frame))

        done, pending = wait(futures, return_when=FIRST_EXCEPTION)
        for future in done:
            exception = future.exception()
            if exception is not None:
                stop_event.set()
                for pending_future in pending:
                    pending_future.cancel()
                raise exception

        for future in futures:
            future.result()

    return exported_counter["value"]
