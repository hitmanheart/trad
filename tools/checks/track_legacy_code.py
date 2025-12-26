from pathlib import Path
from typing import Any


def collect_legacy_files(root_dir: Path | None = None, phases: list[int] | None = None) -> dict[str, Any]:
    root_dir = root_dir or Path('.')
    registry: dict[str, Any] = {}
    phases = phases or []
    return registry


def analyze_legacy_config(config: dict[str, Any]) -> list[str]:
    tasks: list[Any] = config.get("tasks", [])
    legacy_items: list[str] = []
    for task in tasks:
        if isinstance(task, str):
            legacy_items.append(task)
    return legacy_items
