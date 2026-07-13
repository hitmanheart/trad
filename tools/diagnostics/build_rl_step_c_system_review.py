"""
文件路径：tools/diagnostics/build_rl_step_c_system_review.py
文件名：build_rl_step_c_system_review.py
文件职责：手动构建 Step C `readonly_candidate_for_rl` 字段的系统级复核卡。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    RL_STEP_C_ALLOWED_FIELDS,
    generate_review_readout_artifact,
)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_nonempty_strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RL Step C system review artifact.")
    parser.add_argument("--field", choices=sorted(RL_STEP_C_ALLOWED_FIELDS), required=True)
    parser.add_argument("--input-root", default="runtime_data")
    parser.add_argument("--output-root", default="runtime_data")
    parser.add_argument("--history-keep", type=int, default=10)
    args = parser.parse_args()

    payload = generate_review_readout_artifact(
        artifact_kind="rl_step_c_system_review",
        field=str(args.field),
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=True,
        history_keep=int(args.history_keep),
    )
    print(f"build_rl_step_c_system_review ok field={str(payload.get('field') or '')}")
    print(f"apply_path {str(payload.get('apply_path') or '')}")
    print(f"apply_path_status {str(payload.get('apply_path_status') or '')}")
    print(f"system_review_status {str(payload.get('system_review_status') or '')}")
    print(f"blocking_reason {str(payload.get('blocking_reason') or '')}")
    path_blockers = _as_nonempty_strings(payload.get("path_blockers"))
    print(f"path_blockers {','.join(path_blockers)}")
    artifacts = _dict_or_empty(payload.get("artifacts"))
    print(f"last_path {str(artifacts.get('last_path') or '')}")


if __name__ == "__main__":
    main()
