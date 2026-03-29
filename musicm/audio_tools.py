from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .models import AudioMetadata


@dataclass(slots=True)
class AudioAnalysis:
    frame_times_ms: np.ndarray
    spectrum: np.ndarray
    duration_ms: int
    frame_step_ms: float
    sample_rate: int
    fps: int
    bands: int
    cache_path: str = ""

    def bands_at(self, position_ms: int) -> np.ndarray:
        if self.spectrum.size == 0:
            return np.zeros(self.bands, dtype=np.float32)
        if len(self.spectrum) == 1:
            return self.spectrum[0]

        frame_position = position_ms / max(self.frame_step_ms, 1.0)
        left = int(np.clip(np.floor(frame_position), 0, len(self.spectrum) - 1))
        right = min(left + 1, len(self.spectrum) - 1)
        amount = float(frame_position - left)
        if left == right:
            return self.spectrum[left]
        return self.spectrum[left] * (1.0 - amount) + self.spectrum[right] * amount


def probe_audio(audio_path: str | Path) -> AudioMetadata:
    path = Path(audio_path)
    args = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = subprocess.run(
        args,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    payload = json.loads(result.stdout or "{}")
    streams = payload.get("streams", [])
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), {})
    format_info = payload.get("format", {})
    tags = {
        str(key).lower(): value
        for key, value in (format_info.get("tags") or {}).items()
    }

    duration_raw = format_info.get("duration") or audio_stream.get("duration") or 0
    bitrate_raw = format_info.get("bit_rate") or audio_stream.get("bit_rate")
    sample_rate_raw = audio_stream.get("sample_rate") or 0
    channels_raw = audio_stream.get("channels") or 0

    return AudioMetadata(
        duration_ms=int(float(duration_raw) * 1000) if duration_raw else 0,
        sample_rate=int(sample_rate_raw or 0),
        channels=int(channels_raw or 0),
        bitrate_kbps=int(int(bitrate_raw) / 1000) if bitrate_raw else None,
        title=str(tags.get("title") or path.stem),
        artist=str(tags.get("artist") or tags.get("album_artist") or ""),
        album=str(tags.get("album") or ""),
        format_name=str(format_info.get("format_name") or ""),
    )


def load_or_create_analysis(
    audio_path: str | Path,
    cache_dir: str | Path,
    *,
    target_sample_rate: int = 22050,
    fps: int = 30,
    bands: int = 72,
) -> AudioAnalysis:
    path = Path(audio_path)
    cache_root = Path(cache_dir)
    cache_root.mkdir(parents=True, exist_ok=True)

    key = _analysis_key(path, target_sample_rate=target_sample_rate, fps=fps, bands=bands)
    cache_path = cache_root / f"{key}.npz"
    if cache_path.exists():
        with np.load(cache_path) as cached:
            return AudioAnalysis(
                frame_times_ms=cached["frame_times_ms"],
                spectrum=cached["spectrum"],
                duration_ms=int(cached["duration_ms"]),
                frame_step_ms=float(cached["frame_step_ms"]),
                sample_rate=int(cached["sample_rate"]),
                fps=int(cached["fps"]),
                bands=int(cached["bands"]),
                cache_path=str(cache_path),
            )

    samples = _decode_audio_to_mono(path, target_sample_rate)
    frame_times_ms, spectrum = _compute_spectrum(samples, target_sample_rate, fps=fps, bands=bands)
    duration_ms = int(round((len(samples) / max(target_sample_rate, 1)) * 1000))
    frame_step_ms = 1000.0 / max(fps, 1)

    np.savez_compressed(
        cache_path,
        frame_times_ms=frame_times_ms,
        spectrum=spectrum,
        duration_ms=np.array(duration_ms, dtype=np.int32),
        frame_step_ms=np.array(frame_step_ms, dtype=np.float32),
        sample_rate=np.array(target_sample_rate, dtype=np.int32),
        fps=np.array(fps, dtype=np.int32),
        bands=np.array(bands, dtype=np.int32),
    )

    return AudioAnalysis(
        frame_times_ms=frame_times_ms,
        spectrum=spectrum,
        duration_ms=duration_ms,
        frame_step_ms=frame_step_ms,
        sample_rate=target_sample_rate,
        fps=fps,
        bands=bands,
        cache_path=str(cache_path),
    )


def _analysis_key(path: Path, *, target_sample_rate: int, fps: int, bands: int) -> str:
    stat = path.stat()
    raw = "|".join(
        [
            str(path.resolve()),
            str(stat.st_size),
            str(stat.st_mtime_ns),
            str(target_sample_rate),
            str(fps),
            str(bands),
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _decode_audio_to_mono(path: Path, target_sample_rate: int) -> np.ndarray:
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        str(target_sample_rate),
        "-acodec",
        "pcm_f32le",
        "-",
    ]
    result = subprocess.run(args, check=True, capture_output=True)
    samples = np.frombuffer(result.stdout, dtype=np.float32)
    if samples.size == 0:
        raise RuntimeError(f"无法解码音频文件: {path}")
    return samples


def _compute_spectrum(
    samples: np.ndarray,
    sample_rate: int,
    *,
    fps: int,
    bands: int,
) -> tuple[np.ndarray, np.ndarray]:
    window_size = 4096
    hop = max(1, int(sample_rate / max(fps, 1)))
    starts = np.arange(0, len(samples), hop, dtype=np.int64)
    if starts.size == 0:
        starts = np.array([0], dtype=np.int64)

    window = np.hanning(window_size).astype(np.float32)
    fft_freqs = np.fft.rfftfreq(window_size, d=1.0 / sample_rate)
    min_freq = 30.0
    max_freq = max(min_freq * 2.0, sample_rate / 2.0)
    freq_edges = np.geomspace(min_freq, max_freq, num=bands + 1)

    band_slices: list[tuple[int, int]] = []
    for index in range(bands):
        left = int(np.searchsorted(fft_freqs, freq_edges[index], side="left"))
        right = int(np.searchsorted(fft_freqs, freq_edges[index + 1], side="right"))
        right = max(right, left + 1)
        band_slices.append((left, right))

    spectrum = np.zeros((len(starts), bands), dtype=np.float32)
    batch_size = 192
    for batch_start in range(0, len(starts), batch_size):
        batch_starts = starts[batch_start : batch_start + batch_size]
        frames = np.zeros((len(batch_starts), window_size), dtype=np.float32)
        for row, frame_start in enumerate(batch_starts):
            frame_end = min(int(frame_start + window_size), len(samples))
            chunk = samples[int(frame_start) : frame_end]
            frames[row, : len(chunk)] = chunk
        magnitudes = np.abs(np.fft.rfft(frames * window, axis=1))
        magnitudes = np.log1p(magnitudes * 10.0)

        for band_index, (left, right) in enumerate(band_slices):
            band_values = magnitudes[:, left:right]
            spectrum[batch_start : batch_start + len(batch_starts), band_index] = band_values.mean(axis=1)

    if len(spectrum) > 2:
        spectrum[1:-1] = (
            spectrum[:-2] * 0.18
            + spectrum[1:-1] * 0.64
            + spectrum[2:] * 0.18
        )

    upper = float(np.percentile(spectrum, 99.4)) if spectrum.size else 1.0
    upper = upper or 1.0
    spectrum = np.clip(spectrum / upper, 0.0, 1.0).astype(np.float32)
    spectrum = np.power(spectrum, 0.8).astype(np.float32)

    frame_times_ms = (starts.astype(np.float32) / sample_rate) * 1000.0
    return frame_times_ms, spectrum
