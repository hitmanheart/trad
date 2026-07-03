"""
文件路径：tests/unit/test_global_state_governance.py
文件名：test_global_state_governance.py
文件职责：锁定 zinfra/zservices/zcore/strategies 中现有 global 状态声明清单，防止绕过 DI 的进程内状态继续无登记扩散。
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

SCAN_ROOTS = ("zinfra", "zservices", "zcore", "strategies")

ALLOWED_GLOBAL_DECLARATIONS: set[tuple[str, str]] = set()

ALLOWED_GLOBAL_REASONS = {
    key: "legacy_process_local_singleton_or_lazy_import; must not expand without DI/canonical boundary review"
    for key in ALLOWED_GLOBAL_DECLARATIONS
}


def _collect_global_declarations() -> Counter[tuple[str, str]]:
    repo_root = Path(__file__).resolve().parents[2]
    found: Counter[tuple[str, str]] = Counter()
    for root_name in SCAN_ROOTS:
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                text = line.strip()
                if not text.startswith("global "):
                    continue
                for name in [part.strip() for part in text.removeprefix("global ").split(",")]:
                    if name:
                        found[(relpath, name)] += 1
    return found


def test_global_state_declarations_stay_explicitly_allowlisted() -> None:
    found = _collect_global_declarations()
    assert found == Counter(ALLOWED_GLOBAL_DECLARATIONS)


def test_global_state_allowlist_entries_have_reasons() -> None:
    missing = sorted(
        f"{path}:{name}"
        for path, name in ALLOWED_GLOBAL_DECLARATIONS
        if not str(ALLOWED_GLOBAL_REASONS.get((path, name)) or "").strip()
    )
    assert missing == []
