#!/usr/bin/env python3
"""
文件路径：tools/render_quantstats_report.py
文件名：render_quantstats_report.py
文件职责：
- 以只读方式把 offline_eval / paper_trading 等已有评估事实渲染成 QuantStats HTML tear sheet；
- 优先消费 daily_returns，缺失时才回退到 portfolio_history 推导收益序列；
- 产物只写到 runtime_data/experiments/quantstats 与 reports/research/quantstats，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_MANIFEST_VERSION = "quantstats_readonly_report_v1"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(value or "").strip())
    return slug.strip("._") or "default"


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("json_root_must_be_object")
    return payload


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_quantstats_module() -> Any:
    try:
        return importlib.import_module("quantstats")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "quantstats_not_installed: 当前环境缺少 quantstats；先安装 requirements.txt 里的 quantstats 再运行本工具。"
        ) from exc


def _resolve_section_payload(
    payload: dict[str, Any],
    *,
    result_key: str,
    section: str,
) -> tuple[dict[str, Any], str, str, dict[str, Any]]:
    result_key_eff = str(result_key or "").strip()
    section_eff = str(section or "").strip() or "candidate"
    diagnostics: dict[str, Any] = {"auto_selected_result_key": False}

    results_obj = payload.get("results")
    if isinstance(results_obj, dict) and results_obj:
        results: dict[Any, Any] = results_obj
        if not result_key_eff:
            ordered_keys = sorted(str(key) for key in results.keys())
            if len(ordered_keys) == 1:
                result_key_eff = ordered_keys[0]
            elif "default__60" in results:
                result_key_eff = "default__60"
            else:
                result_key_eff = ordered_keys[0]
            diagnostics["auto_selected_result_key"] = True
        row = results.get(result_key_eff)
        if not isinstance(row, dict):
            raise ValueError(f"missing_result_key:{result_key_eff}")
        current: Any = row
        for token in section_eff.split("."):
            if not isinstance(current, dict):
                raise ValueError(f"invalid_section_path:{section_eff}")
            current = current.get(token)
        if not isinstance(current, dict):
            raise ValueError(f"section_payload_must_be_object:{section_eff}")
        return current, result_key_eff, section_eff, diagnostics

    if "result" in payload:
        result_key_eff = result_key_eff or "result"
        current2: Any = payload.get("result")
        section_tokens = [token for token in section_eff.split(".") if token and token != "result"]
        for token in section_tokens:
            if not isinstance(current2, dict):
                raise ValueError(f"invalid_section_path:{section_eff}")
            current2 = current2.get(token)
        if not isinstance(current2, dict):
            raise ValueError(f"section_payload_must_be_object:{section_eff}")
        return current2, result_key_eff, section_eff, diagnostics

    if isinstance(payload.get("raw"), dict) or isinstance(payload.get("portfolio_history"), list):
        return payload, result_key_eff or "root", section_eff or "root", diagnostics

    raise ValueError("unsupported_report_shape")


def _coerce_numeric_list(values: Any) -> list[float]:
    out: list[float] = []
    if not isinstance(values, list):
        return out
    for value in values:
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            continue
    return out


def _extract_portfolio_history(section_payload: dict[str, Any]) -> list[dict[str, Any]]:
    portfolio_history_obj = section_payload.get("portfolio_history")
    portfolio_history = portfolio_history_obj if isinstance(portfolio_history_obj, list) else []
    return [item for item in portfolio_history if isinstance(item, dict)]


def _date_index_from_portfolio_history(
    portfolio_history: list[dict[str, Any]],
    *,
    expected_length: int,
) -> pd.DatetimeIndex | None:
    if not portfolio_history:
        return None
    dates: list[pd.Timestamp] = []
    for row in portfolio_history:
        raw = str(row.get("date") or "").strip()
        if not raw:
            return None
        ts = pd.to_datetime(raw, errors="coerce")
        if pd.isna(ts):
            return None
        dates.append(pd.Timestamp(ts).normalize())
    if len(dates) >= expected_length + 1:
        trimmed = dates[1 : expected_length + 1]
        if len(trimmed) == expected_length:
            return pd.DatetimeIndex(trimmed)
    if len(dates) == expected_length:
        return pd.DatetimeIndex(dates)
    return None


def _build_synthetic_index(
    *,
    start_date: str,
    end_date: str,
    periods: int,
) -> tuple[pd.DatetimeIndex, str]:
    start = pd.to_datetime(str(start_date or "").strip(), errors="coerce")
    end = pd.to_datetime(str(end_date or "").strip(), errors="coerce")
    if periods <= 0:
        return pd.DatetimeIndex([]), "empty"
    if not pd.isna(start):
        return pd.bdate_range(start=pd.Timestamp(start).normalize(), periods=periods), "synthetic_business_days_from_start_date"
    if not pd.isna(end):
        return pd.bdate_range(end=pd.Timestamp(end).normalize(), periods=periods), "synthetic_business_days_from_end_date"
    return pd.bdate_range(end=pd.Timestamp(datetime.now()).normalize(), periods=periods), "synthetic_business_days_from_now"


def _build_returns_series(section_payload: dict[str, Any]) -> tuple[pd.Series, dict[str, Any]]:
    raw_obj = section_payload.get("raw")
    raw: dict[str, Any] = raw_obj if isinstance(raw_obj, dict) else {}
    portfolio_history = _extract_portfolio_history(section_payload)
    daily_returns = _coerce_numeric_list(raw.get("daily_returns"))
    start_date = str(raw.get("start_date") or section_payload.get("start_date") or "").strip()
    end_date = str(raw.get("end_date") or section_payload.get("end_date") or "").strip()

    if daily_returns:
        index = _date_index_from_portfolio_history(portfolio_history, expected_length=len(daily_returns))
        index_source = "portfolio_history_dates_aligned_to_daily_returns"
        if index is None:
            index, index_source = _build_synthetic_index(
                start_date=start_date,
                end_date=end_date,
                periods=len(daily_returns),
            )
        series = pd.Series(daily_returns, index=index, dtype=float)
        return series, {
            "returns_source": "raw.daily_returns",
            "index_source": str(index_source),
            "returns_count": int(len(series)),
            "start_date": str(series.index.min().date()) if len(series) else "",
            "end_date": str(series.index.max().date()) if len(series) else "",
        }

    if len(portfolio_history) >= 2:
        dates: list[pd.Timestamp] = []
        values: list[float] = []
        for row in portfolio_history:
            raw_date = str(row.get("date") or "").strip()
            if not raw_date:
                continue
            ts = pd.to_datetime(raw_date, errors="coerce")
            if pd.isna(ts):
                continue
            try:
                raw_value = row.get("portfolio_value")
                if raw_value is None:
                    continue
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
            dates.append(pd.Timestamp(ts).normalize())
            values.append(value)
        if len(values) >= 2 and len(values) == len(dates):
            series = pd.Series(values, index=pd.DatetimeIndex(dates), dtype=float).pct_change().dropna()
            return series, {
                "returns_source": "portfolio_history_derived",
                "index_source": "portfolio_history_dates",
                "returns_count": int(len(series)),
                "start_date": str(series.index.min().date()) if len(series) else "",
                "end_date": str(series.index.max().date()) if len(series) else "",
            }

    raise ValueError("quantstats_returns_unavailable: 缺少 raw.daily_returns，且无法从 portfolio_history 推导收益序列。")


def _render_quantstats_html(
    quantstats_module: Any,
    *,
    returns: pd.Series,
    output_path: Path,
    title: str,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    reports = getattr(quantstats_module, "reports", None)
    if reports is None or not callable(getattr(reports, "html", None)):
        raise RuntimeError("quantstats_reports_html_unavailable")
    try:
        reports.html(returns, output=str(output_path), title=str(title))
    except TypeError:
        reports.html(returns, output=str(output_path))


def render_quantstats_readonly_report(
    *,
    report_path: Path,
    repo_root: Path,
    runtime_root: Path,
    result_key: str,
    section: str,
    title_prefix: str,
) -> dict[str, Any]:
    payload = _read_json(report_path)
    section_payload, result_key_eff, section_eff, selection_diag = _resolve_section_payload(
        payload,
        result_key=result_key,
        section=section,
    )
    returns, returns_diag = _build_returns_series(section_payload)
    if returns.empty:
        raise ValueError("quantstats_returns_empty")

    quantstats_module = _load_quantstats_module()
    ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    source_stem = _slugify(report_path.stem)
    result_slug = _slugify(result_key_eff)
    section_slug = _slugify(section_eff.replace(".", "_"))
    report_id = f"quantstats_{source_stem}_{result_slug}_{section_slug}_{ts}"

    experiment_root = runtime_root / "experiments" / "quantstats" / report_id
    report_root = repo_root / "reports" / "research" / "quantstats" / report_id
    html_path = report_root / "tear_sheet.html"
    manifest_path = experiment_root / "manifest.json"
    summary_path = experiment_root / "summary.json"
    history_path = runtime_root / "experiments" / "quantstats" / "history" / f"{report_id}.json"
    last_path = runtime_root / "experiments" / "quantstats" / "quantstats_readonly_last.json"
    report_summary_path = report_root / "summary.json"
    returns_snapshot_path = experiment_root / "returns_snapshot.json"

    title = f"{str(title_prefix or 'QuantStats')} | {result_key_eff} | {section_eff}"
    _render_quantstats_html(
        quantstats_module,
        returns=returns,
        output_path=html_path,
        title=title,
    )

    returns_snapshot = [
        {"date": str(pd.Timestamp(str(idx)).date()), "return": float(value)}
        for idx, value in returns.items()
    ]
    _write_json(returns_snapshot_path, returns_snapshot)

    summary = {
        "schema_version": _MANIFEST_VERSION,
        "status": "completed",
        "generated_at_utc": _utc_now_iso(),
        "report_id": str(report_id),
        "source_report_path": _normalize_path(report_path),
        "result_key": str(result_key_eff),
        "section": str(section_eff),
        "returns_source": str(returns_diag.get("returns_source") or ""),
        "index_source": str(returns_diag.get("index_source") or ""),
        "returns_count": int(returns_diag.get("returns_count") or 0),
        "start_date": str(returns_diag.get("start_date") or ""),
        "end_date": str(returns_diag.get("end_date") or ""),
        "selection_diagnostics": dict(selection_diag),
        "facts_only": True,
        "artifacts": {
            "experiment_root": _normalize_path(experiment_root),
            "manifest_path": _normalize_path(manifest_path),
            "summary_path": _normalize_path(summary_path),
            "history_path": _normalize_path(history_path),
            "last_path": _normalize_path(last_path),
            "report_root": _normalize_path(report_root),
            "html_path": _normalize_path(html_path),
            "report_summary_path": _normalize_path(report_summary_path),
            "returns_snapshot_path": _normalize_path(returns_snapshot_path),
        },
    }
    manifest = {
        "schema_version": _MANIFEST_VERSION,
        "status": "completed",
        "generated_at_utc": str(summary["generated_at_utc"]),
        "report_id": str(report_id),
        "source_report_path": _normalize_path(report_path),
        "result_key": str(result_key_eff),
        "section": str(section_eff),
        "html_path": _normalize_path(html_path),
        "summary_path": _normalize_path(summary_path),
        "history_path": _normalize_path(history_path),
        "last_path": _normalize_path(last_path),
        "notes": [
            "readonly_report_only",
            "must_not_rewrite_offline_eval_metrics",
            "research_outputs_only",
        ],
    }
    _write_json(manifest_path, manifest)
    _write_json(summary_path, summary)
    _write_json(report_summary_path, summary)
    _write_json(history_path, summary)
    _write_json(last_path, summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="把已有评估事实渲染为 QuantStats 只读报告")
    parser.add_argument(
        "--report-path",
        default=str((_REPO_ROOT / "runtime_data" / "trading_plan_offline_eval_last.json").as_posix()),
        help="默认读取 runtime_data/trading_plan_offline_eval_last.json",
    )
    parser.add_argument("--result-key", default="", help="例如 stable__60；留空时自动选单条或 default__60")
    parser.add_argument("--section", default="candidate", help="例如 candidate / candidate_governed / baselines.equal_weight / result")
    parser.add_argument("--runtime-root", default=str((_REPO_ROOT / "runtime_data").as_posix()), help="研究产物 runtime root")
    parser.add_argument("--repo-root", default=str(_REPO_ROOT.as_posix()), help="默认仓库根目录")
    parser.add_argument("--title-prefix", default="QuantStats Readonly", help="HTML 标题前缀")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    summary = render_quantstats_readonly_report(
        report_path=Path(str(args.report_path)).resolve(),
        repo_root=Path(str(args.repo_root)).resolve(),
        runtime_root=Path(str(args.runtime_root)).resolve(),
        result_key=str(args.result_key or "").strip(),
        section=str(args.section or "").strip() or "candidate",
        title_prefix=str(args.title_prefix or "").strip() or "QuantStats Readonly",
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"status: {summary.get('status')}")
        print(f"report_id: {summary.get('report_id')}")
        print(f"returns_source: {summary.get('returns_source')}")
        print(f"html_path: {((summary.get('artifacts') or {}).get('html_path') if isinstance(summary.get('artifacts'), dict) else '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
