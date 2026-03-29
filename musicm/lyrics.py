from __future__ import annotations

import json
from typing import Iterable

from .models import LyricLine


def parse_lyrics_text(text: str) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for raw_line in text.splitlines():
        cleaned = raw_line.strip()
        if cleaned:
            lines.append(LyricLine(text=cleaned))
    return lines


def parse_lyrics_json_text(text: str) -> list[LyricLine]:
    payload = json.loads(text)
    if isinstance(payload, dict):
        payload = payload.get("lyrics", [])
    if not isinstance(payload, list):
        raise ValueError("歌词 JSON 格式不正确，应为数组或包含 lyrics 数组的对象。")

    indexed_lines: list[tuple[int, LyricLine]] = []
    for order, item in enumerate(payload):
        if not isinstance(item, dict):
            continue
        raw_text = str(item.get("text", "")).strip()
        if not raw_text:
            continue

        raw_start = item.get("start_ms")
        start_ms = None if raw_start in (None, "") else max(0, int(float(raw_start)))
        raw_index = item.get("index")
        index = int(raw_index) if raw_index is not None else order
        indexed_lines.append((index, LyricLine(text=raw_text, start_ms=start_ms)))

    indexed_lines.sort(key=lambda pair: pair[0])
    return [line for _, line in indexed_lines]


def merge_lines_preserving_timing(
    new_lines: Iterable[LyricLine],
    existing_lines: list[LyricLine],
) -> list[LyricLine]:
    merged: list[LyricLine] = []
    for index, line in enumerate(new_lines):
        start_ms = existing_lines[index].start_ms if index < len(existing_lines) else None
        merged.append(LyricLine(text=line.text, start_ms=start_ms))
    return merged


def lyrics_to_text(lines: list[LyricLine]) -> str:
    return "\n".join(line.text for line in lines)


def build_timed_lyrics(lines: list[LyricLine], duration_ms: int) -> list[dict[str, int | str]]:
    timed_rows: list[tuple[int, LyricLine]] = [
        (index, line) for index, line in enumerate(lines) if line.start_ms is not None
    ]
    payload: list[dict[str, int | str]] = []
    for position, (index, line) in enumerate(timed_rows):
        next_start = duration_ms
        if position + 1 < len(timed_rows):
            next_start = timed_rows[position + 1][1].start_ms or duration_ms
        payload.append(
            {
                "index": index,
                "text": line.text,
                "start_ms": int(line.start_ms or 0),
                "end_ms": int(max(next_start, line.start_ms or 0)),
            }
        )
    return payload


def current_lyric_state(
    lines: list[LyricLine],
    position_ms: int,
) -> tuple[int, float]:
    if not lines:
        return 0, 0.0

    timed: list[tuple[int, int]] = [
        (index, int(line.start_ms))
        for index, line in enumerate(lines)
        if line.start_ms is not None
    ]
    if not timed:
        return 0, 0.0

    current_slot = 0
    for slot, (_, start_ms) in enumerate(timed):
        if position_ms >= start_ms:
            current_slot = slot
        else:
            break

    current_index, current_start = timed[current_slot]
    progress = 0.0
    if current_slot + 1 < len(timed):
        next_start = timed[current_slot + 1][1]
        span = max(1, next_start - current_start)
        progress = min(max((position_ms - current_start) / span, 0.0), 1.0)
    return current_index, progress
