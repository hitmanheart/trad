"""
File: tools/diagnostics/tushare_connection_check.py
Purpose: Manual diagnostic tool for Tushare connectivity. Not a pytest test.

Default behavior is offline-safe: it will NOT issue any network requests unless --live is set.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    # Ensure in-repo packages (e.g., config/) win over any site-packages name conflicts.
    sys.path.insert(0, str(_REPO_ROOT))

# Guard against third-party packages polluting sys.modules["config"].
cfg_mod = sys.modules.get("config")
cfg_file = str(getattr(cfg_mod, "__file__", "") or "")
expected_cfg = str((_REPO_ROOT / "config" / "__init__.py").resolve())
if cfg_mod is not None and cfg_file and cfg_file != expected_cfg:
    sys.modules.pop("config", None)

# Eagerly import the in-repo config package to stabilize subsequent imports.
importlib.import_module("config")


def _mask_token(token: str) -> str:
    token = (token or "").strip()
    if not token:
        return ""
    if len(token) <= 10:
        return "***"
    return f"{token[:6]}...{token[-4:]}"


def _resolve_tushare_token() -> str:
    env_token = (os.environ.get("TUSHARE_TOKEN") or "").strip()
    if env_token:
        return env_token

    try:
        from config.unified_config_v2 import get_data_source_config

        ds = get_data_source_config()
        section = getattr(ds, "tushare", {}) or {}
        if isinstance(section, dict):
            return str(section.get("token") or "").strip()
    except Exception:
        return ""

    return ""


def _run_live_checks(*, token: str) -> int:
    # Lazy import: keep offline usage safe even if tushare isn't installed.
    import tushare as ts

    ts.set_token(token)
    pro = ts.pro_api()

    # Minimal live calls: keep them small and deterministic.
    df = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name")
    if df is None or len(df) == 0:
        raise RuntimeError("stock_basic returned empty result")

    cal = pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240131")
    if cal is None or len(cal) == 0:
        raise RuntimeError("trade_cal returned empty result")

    print(f"OK: stock_basic rows={len(df)}; trade_cal rows={len(cal)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Actually perform network calls. Default is offline-safe (no network).",
    )
    args = parser.parse_args(argv)

    token = _resolve_tushare_token()
    if not token:
        print("ERROR: missing TUSHARE_TOKEN (env) and no token in unified config.")
        return 2

    print(f"Token: {_mask_token(token)}")

    if not args.live:
        print("Offline-safe mode: skipping network calls. Use --live to run live checks.")
        return 0

    try:
        return _run_live_checks(token=token)
    except Exception as e:
        print(f"ERROR: live check failed: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
