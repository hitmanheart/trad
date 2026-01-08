from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def get_runtime_dir(history_dir: str) -> Path:
    # SSOT: runtime snapshots live under project-root `runtime_data/`.
    # Do NOT couple runtime paths to `history_dir`, otherwise Web/UI and
    # scheduler may observe different snapshot locations.
    _ = history_dir
    return Path("runtime_data")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
