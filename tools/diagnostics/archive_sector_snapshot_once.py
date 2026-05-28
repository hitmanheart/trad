#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/archive_sector_snapshot_once.py
文件名：archive_sector_snapshot_once.py
文件职责：
- 复用正式下载主链，手工归档一次最新 `ths_index / ths_member` 快照；
- 目的不是伪造旧历史，而是避免未来继续扩大板块成员历史证据缺口。
"""

from __future__ import annotations

import argparse
import json
from typing import Any, cast

from share.types import DataType
from zservices.data.data_download_web_service import DataDownloadWebService


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _short(payload: dict[str, Any]) -> dict[str, Any]:
    global_results = _as_dict(payload.get("global_results"))
    return {
        "status": payload.get("status"),
        "message": "本工具只归档当前快照，不补伪历史。",
        "global_results": {
            "ths_index": global_results.get("ths_index"),
            "ths_member": global_results.get("ths_member"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", type=float, default=0.01, help="保持与 scheduler 同口径的小正数即可。")
    args = parser.parse_args()

    svc = cast(Any, DataDownloadWebService)()
    payload = svc.download_initial_data(
        years=max(float(args.years), 0.01),
        data_types=[DataType.THS_INDEX, DataType.THS_MEMBER],
    )
    payload_dict = _as_dict(payload)
    print(json.dumps(_short(payload_dict), ensure_ascii=False, indent=2))
    return 0 if str(payload_dict.get("status") or "") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
