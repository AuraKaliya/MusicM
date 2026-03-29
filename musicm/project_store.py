from __future__ import annotations

import json
from pathlib import Path

from .models import ProjectConfig


def save_project(project: ProjectConfig, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(project.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_project(path: str | Path) -> ProjectConfig:
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    return ProjectConfig.from_dict(payload)


def save_session(project: ProjectConfig, path: str | Path, *, project_file_path: str = "") -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "project_file_path": project_file_path,
                "project": project.to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def load_session(path: str | Path) -> tuple[ProjectConfig, str]:
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    project = ProjectConfig.from_dict(payload.get("project", {}))
    project_file_path = str(payload.get("project_file_path", ""))
    return project, project_file_path
