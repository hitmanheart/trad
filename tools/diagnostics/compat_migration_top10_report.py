#!/usr/bin/env python3
"""
文件路径: tools/diagnostics/compat_migration_top10_report.py
文件名: compat_migration_top10_report.py
主要功能/职责: 基于 compat_surface_inventory_last.json 生成"迁移/清理优先级 Top10"的 facts-only 清单，
用于人工审阅与逐条迁移删除（不自动下结论、不自动删除代码）。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from share.utils.utc_time import utc_now

RUNTIME_DIR = Path("runtime_data")
INVENTORY_LAST = RUNTIME_DIR / "compat_surface_inventory_last.json"
OUT_LAST = RUNTIME_DIR / "compat_migration_top10_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "compat_migration_top10_history"


@dataclass(frozen=True)
class TopCandidate:
    module: str
    path: str
    header_evidence: list[dict[str, Any]]
    import_ref_count_total: int
    import_ref_count_prod: int
    import_ref_count_tests: int
    import_ref_samples: list[dict[str, Any]]
    string_ref_count_total: int
    string_ref_count_prod: int
    string_ref_count_tests: int


def _now_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_inventory() -> dict[str, Any]:
    if not INVENTORY_LAST.exists():
        raise FileNotFoundError(
            f"missing inventory: {INVENTORY_LAST} (run tools/diagnostics/compat_surface_inventory.py first)"
        )
    data = json.loads(INVENTORY_LAST.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("inventory payload must be a JSON object")
    if not data.get("facts_only", False):
        raise ValueError("inventory is not marked facts_only; refuse to continue")
    return data


def _score(c: dict[str, Any]) -> tuple[int, int, int, str]:
    # Lower prod import refs => higher review priority.
    # Then lower total refs; then more header evidence (legacy/shim keyword hits).
    evidence_len = len(c.get("header_evidence", []) or [])
    return (
        int(c.get("import_ref_count_prod", 0)),
        int(c.get("import_ref_count_total", 0)),
        -evidence_len,
        str(c.get("module", "")),
    )


def main() -> int:
    inv = _load_inventory()
    candidates: list[dict[str, Any]] = list(inv.get("candidates") or [])

    ranked = sorted(candidates, key=_score)
    top = ranked[:10]

    top10: list[TopCandidate] = []
    for c in top:
        # Keep the payload small (facts-only); samples are for quick grep follow-up.
        samples = list(c.get("import_ref_samples") or [])[:5]
        top10.append(
            TopCandidate(
                module=str(c.get("module", "")),
                path=str(c.get("path", "")),
                header_evidence=list(c.get("header_evidence") or []),
                import_ref_count_total=int(c.get("import_ref_count_total", 0)),
                import_ref_count_prod=int(c.get("import_ref_count_prod", 0)),
                import_ref_count_tests=int(c.get("import_ref_count_tests", 0)),
                import_ref_samples=samples,
                string_ref_count_total=int(c.get("string_ref_count_total", 0)),
                string_ref_count_prod=int(c.get("string_ref_count_prod", 0)),
                string_ref_count_tests=int(c.get("string_ref_count_tests", 0)),
            )
        )

    run_id = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": _now_iso(),
        "facts_only": True,
        "inputs": {
            "inventory_last": str(INVENTORY_LAST),
            "inventory_run_id": inv.get("run_id"),
            "inventory_generated_at": inv.get("generated_at"),
            "ranking": {
                "primary": "import_ref_count_prod asc",
                "secondary": "import_ref_count_total asc",
                "tertiary": "header_evidence_count desc",
            },
        },
        "summary": {
            "candidates_total": len(candidates),
            "selected_top10": len(top10),
            "note": "Top10 仅用于审阅优先级，不代表可以直接删除；必须逐条确认生产引用与替代路径。",
        },
        "top10": [asdict(x) for x in top10],
    }

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ts = utc_now().strftime("%Y%m%d_%H%M%S")
    (OUT_HIST_DIR / f"compat_migration_top10_{ts}_{run_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("compat_migration_top10_report ok")
    print(f"candidates {len(candidates)}")
    print(f"top10 {len(top10)}")
    print(f"wrote {OUT_LAST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
