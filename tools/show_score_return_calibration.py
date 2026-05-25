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


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default="runtime_data/score_return_calibration_last.json")
    ap.add_argument("--max-buckets", type=int, default=6)
    return ap.parse_args()


def _fmt_pct(x) -> str:  # noqa: ANN001
    try:
        if x is None:
            return "-"
        return f"{float(x)*100:.2f}%"
    except (TypeError, ValueError, OverflowError):
        return "-"


def main() -> int:
    args = _parse_args()
    p = Path(str(args.path))
    if not p.exists():
        print(f"missing: {p}")
        return 2

    obj = json.loads(p.read_text(encoding="utf-8"))
    diag = obj.get("diagnostics") if isinstance(obj.get("diagnostics"), dict) else {}
    inp = obj.get("inputs") if isinstance(obj.get("inputs"), dict) else {}
    window_start = inp.get("window_start")
    window_end_latest = inp.get("window_end_latest") or obj.get("window_end")
    paper_window_start = inp.get("paper_window_start")
    paper_window_end_latest = inp.get("paper_window_end_latest")
    evidence_mode = obj.get("evidence_mode")
    paper_ready = diag.get("ready_for_paper_enforce")
    paper_status = diag.get("paper_status")
    paper_reason = diag.get("paper_reason")
    insufficient_buckets = diag.get("insufficient_buckets_count")
    paper_insufficient_buckets = (
        (obj.get("paper") or {}).get("diagnostics", {}).get("insufficient_buckets_count")
        if isinstance(obj.get("paper"), dict)
        else None
    )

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

    sbh = diag.get("samples_by_horizon") if isinstance(diag.get("samples_by_horizon"), dict) else {}
    if sbh:
        parts = [f"{k}:{int(v or 0)}" for k, v in sorted(sbh.items(), key=lambda kv: int(kv[0]))]
        print("samples_by_horizon(governed)=" + ", ".join(parts))

    psbh = diag.get("paper_samples_by_horizon") if isinstance(diag.get("paper_samples_by_horizon"), dict) else {}
    if psbh:
        parts = [f"{k}:{int(v or 0)}" for k, v in sorted(psbh.items(), key=lambda kv: int(kv[0]))]
        print("samples_by_horizon(paper)=" + ", ".join(parts))

    skipped = diag.get("skipped") if isinstance(diag.get("skipped"), dict) else {}
    if skipped:
        keys = ["missing_calendar", "exit_day_in_future", "missing_price", "missing_score"]
        parts = [f"{k}:{int(skipped.get(k, 0) or 0)}" for k in keys]
        print("skipped=" + ", ".join(parts))

    mec = diag.get("window_end_mode_counts") if isinstance(diag.get("window_end_mode_counts"), dict) else {}
    if mec:
        parts = [f"{k}:{int(v or 0)}" for k, v in sorted(mec.items(), key=lambda kv: kv[0])]
        print("window_end_mode_counts=" + ", ".join(parts))

    res = obj.get("results") if isinstance(obj.get("results"), dict) else {}
    default = res.get("default") if isinstance(res.get("default"), dict) else {}
    if not default:
        return 0

    for h in sorted(default.keys(), key=lambda x: int(x)):
        blk = default.get(h) if isinstance(default.get(h), dict) else {}
        overall = blk.get("overall") if isinstance(blk.get("overall"), dict) else {}
        n = int(overall.get("n_samples") or 0)
        mean = overall.get("expected_net_return_mean")
        p10 = overall.get("expected_net_return_p10")
        p90 = overall.get("expected_net_return_p90")
        print(f"h={h}d | n={n} | mean={_fmt_pct(mean)} | p10={_fmt_pct(p10)} | p90={_fmt_pct(p90)}")

        buckets = blk.get("buckets") if isinstance(blk.get("buckets"), list) else []
        shown = 0
        for b in buckets:
            if not isinstance(b, dict):
                continue
            bn = int(b.get("n_samples") or 0)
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
