"""
文件路径：tools/show_score_return_calibration.py
文件名：show_score_return_calibration.py
文件职责：一行/多行摘要展示 score→return 校准报告（面向非程序用户）。

人话目标：
- 让你快速回答：这份校准“是不是可用”、用了多长窗口、样本量够不够、哪个 horizon 有数据；
- 避免手动打开 JSON 找字段导致漏看/误解（尤其是 ready / stale / exit_day_in_future）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

JsonDict = dict[str, object]


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--path",
        default="",
        help="显式隔离的 score-return 校准报告路径；不再默认读取已退役全局 latest。",
    )
    ap.add_argument("--max-buckets", type=int, default=6)
    return ap.parse_args()


def _fmt_pct(x: object) -> str:
    value = _as_float(x)
    if value is None:
        return "-"
    return f"{value * 100:.2f}%"


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def main() -> int:
    args = _parse_args()
    path_text = str(args.path or "").strip()
    if not path_text:
        print("missing: --path（全局 score_return_calibration latest 已退役，请传入隔离报告路径）")
        return 2
    p = Path(path_text)
    if not p.exists():
        print(f"missing: {p}")
        return 2

    raw_obj = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw_obj, dict):
        print(f"invalid_json_object: {p}")
        return 2
    obj: JsonDict = raw_obj
    diag = _as_dict(obj.get("diagnostics"))
    inp = _as_dict(obj.get("inputs"))
    window_start = inp.get("window_start")
    window_end_latest = inp.get("window_end_latest") or obj.get("window_end")
    paper_window_start = inp.get("paper_window_start")
    paper_window_end_latest = inp.get("paper_window_end_latest")
    evidence_mode = obj.get("evidence_mode")
    paper_ready = diag.get("ready_for_paper_enforce")
    paper_status = diag.get("paper_status")
    paper_reason = diag.get("paper_reason")
    insufficient_buckets = diag.get("insufficient_buckets_count")
    paper = _as_dict(obj.get("paper"))
    paper_diag = _as_dict(paper.get("diagnostics"))
    paper_insufficient_buckets = paper_diag.get("insufficient_buckets_count")

    print(
        " | ".join(
            [
                f"window(governed)={window_start}->{window_end_latest}",
                f"window(paper)={paper_window_start}->{paper_window_end_latest}",
                f"evidence_mode(overall)={evidence_mode}",
                f"status={diag.get('status')}",
                f"reason={diag.get('reason')}",
                f"ready={diag.get('ready_for_governed_enforce')}",
                f"paper_ready={paper_ready}",
                f"paper_status={paper_status}",
                f"paper_reason={paper_reason}",
                f"age_days={diag.get('age_days')}",
                f"n_windows={diag.get('n_windows')}",
                f"n_samples_total={diag.get('n_samples_total')}",
                f"paper_n_samples_total={diag.get('paper_n_samples_total')}",
                f"insufficient_buckets={insufficient_buckets}",
                f"paper_insufficient_buckets={paper_insufficient_buckets}",
            ]
        )
    )

    sbh = _as_dict(diag.get("samples_by_horizon"))
    if sbh:
        parts = [f"{k}:{_as_int(v)}" for k, v in sorted(sbh.items(), key=lambda kv: _as_int(kv[0]))]
        print("samples_by_horizon(governed)=" + ", ".join(parts))

    psbh = _as_dict(diag.get("paper_samples_by_horizon"))
    if psbh:
        parts = [f"{k}:{_as_int(v)}" for k, v in sorted(psbh.items(), key=lambda kv: _as_int(kv[0]))]
        print("samples_by_horizon(paper)=" + ", ".join(parts))

    skipped = _as_dict(diag.get("skipped"))
    if skipped:
        keys = ["missing_calendar", "exit_day_in_future", "missing_price", "missing_score"]
        parts = [f"{k}:{_as_int(skipped.get(k))}" for k in keys]
        print("skipped=" + ", ".join(parts))

    mec = _as_dict(diag.get("window_end_mode_counts"))
    if mec:
        parts = [f"{k}:{_as_int(v)}" for k, v in sorted(mec.items(), key=lambda kv: kv[0])]
        print("window_end_mode_counts=" + ", ".join(parts))

    res = _as_dict(obj.get("results"))
    default = _as_dict(res.get("default"))
    if not default:
        return 0

    for h in sorted(default.keys(), key=_as_int):
        blk = _as_dict(default.get(h))
        overall = _as_dict(blk.get("overall"))
        n = _as_int(overall.get("n_samples"))
        mean = overall.get("expected_net_return_mean")
        p10 = overall.get("expected_net_return_p10")
        p90 = overall.get("expected_net_return_p90")
        print(f"h={h}d | n={n} | mean={_fmt_pct(mean)} | p10={_fmt_pct(p10)} | p90={_fmt_pct(p90)}")

        buckets = _as_list(blk.get("buckets"))
        shown = 0
        for b in buckets:
            if not isinstance(b, dict):
                continue
            bn = _as_int(b.get("n_samples"))
            if bn <= 0:
                continue
            bid = str(b.get("bucket_id") or "?")
            bmean = b.get("expected_net_return_mean")
            print(f"  bucket {bid} | n={bn} | mean={_fmt_pct(bmean)}")
            shown += 1
            if shown >= int(max(1, args.max_buckets)):
                break

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
