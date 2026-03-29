from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class LyricLine:
    text: str
    start_ms: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "start_ms": self.start_ms}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "LyricLine":
        return cls(
            text=str(payload.get("text", "")),
            start_ms=payload.get("start_ms"),
        )


@dataclass(slots=True)
class AudioMetadata:
    duration_ms: int = 0
    sample_rate: int = 0
    channels: int = 0
    bitrate_kbps: int | None = None
    title: str = ""
    artist: str = ""
    album: str = ""
    format_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration_ms": self.duration_ms,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "bitrate_kbps": self.bitrate_kbps,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "format_name": self.format_name,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "AudioMetadata":
        return cls(
            duration_ms=int(payload.get("duration_ms", 0) or 0),
            sample_rate=int(payload.get("sample_rate", 0) or 0),
            channels=int(payload.get("channels", 0) or 0),
            bitrate_kbps=payload.get("bitrate_kbps"),
            title=str(payload.get("title", "")),
            artist=str(payload.get("artist", "")),
            album=str(payload.get("album", "")),
            format_name=str(payload.get("format_name", "")),
        )


@dataclass(slots=True)
class ProjectConfig:
    audio_path: str = ""
    lyrics_path: str = ""
    cover_path: str = ""
    background_path: str = ""
    title: str = ""
    artist: str = ""
    description: str = ""
    aspect_ratio: str = "16:9"
    theme: str = "Cinematic Vinyl"
    lyric_panel_height_percent: int = 76
    lyric_wrap_width_percent: int = 66
    lyric_vertical_trim_px: int = 50
    metadata: AudioMetadata = field(default_factory=AudioMetadata)
    lyrics: list[LyricLine] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "audio_path": self.audio_path,
            "lyrics_path": self.lyrics_path,
            "cover_path": self.cover_path,
            "background_path": self.background_path,
            "title": self.title,
            "artist": self.artist,
            "description": self.description,
            "aspect_ratio": self.aspect_ratio,
            "theme": self.theme,
            "lyric_panel_height_percent": self.lyric_panel_height_percent,
            "lyric_wrap_width_percent": self.lyric_wrap_width_percent,
            "lyric_vertical_trim_px": self.lyric_vertical_trim_px,
            "metadata": self.metadata.to_dict(),
            "lyrics": [line.to_dict() for line in self.lyrics],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ProjectConfig":
        return cls(
            audio_path=str(payload.get("audio_path", "")),
            lyrics_path=str(payload.get("lyrics_path", "")),
            cover_path=str(payload.get("cover_path", "")),
            background_path=str(payload.get("background_path", "")),
            title=str(payload.get("title", "")),
            artist=str(payload.get("artist", "")),
            description=str(payload.get("description", "")),
            aspect_ratio=str(payload.get("aspect_ratio", "16:9")),
            theme=str(payload.get("theme", "Cinematic Vinyl")),
            lyric_panel_height_percent=int(payload.get("lyric_panel_height_percent", 76) or 76),
            lyric_wrap_width_percent=int(payload.get("lyric_wrap_width_percent", 66) or 66),
            lyric_vertical_trim_px=int(payload.get("lyric_vertical_trim_px", 50) or 0),
            metadata=AudioMetadata.from_dict(payload.get("metadata", {})),
            lyrics=[
                LyricLine.from_dict(item)
                for item in payload.get("lyrics", [])
                if isinstance(item, dict)
            ],
        )
