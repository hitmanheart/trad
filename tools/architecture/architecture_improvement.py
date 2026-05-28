"""Architecture improvement placeholder for mypy."""

from typing import Any


class ArchitectureImprovement:
    def run(self) -> None:
        raise NotImplementedError

    def _load_latest_architecture_report(self) -> dict[str, Any]:
        raise NotImplementedError

    def _load_latest_complexity_report(self) -> dict[str, Any]:
        raise NotImplementedError
