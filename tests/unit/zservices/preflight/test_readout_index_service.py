# 文件路径：tests/unit/zservices/preflight/test_readout_index_service.py
# 文件名：test_readout_index_service.py
# 文件职责：回归保护 preflight/readout canonical 入口与旧 shim 导入面的最小转发契约。

from __future__ import annotations

from typing import Any

import pytest

import zservices.preflight.readout.index_service as index_service
import zservices.preflight.readout_index_service as top_level_shim
import zservices.preflight.review_readout_index_service as legacy_shim


def test_generate_review_readout_artifact_dispatches_to_requested_generator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(("cloud_review_payload", dict(kwargs)))
        return {"status": "ok", "source": "fake"}

    monkeypatch.setattr(index_service, "generate_cloud_review_payload", _fake_generator)

    out = index_service.generate_review_readout_artifact(
        artifact_kind="cloud_review_payload",
        input_root="runtime_data",
        output_root="runtime_data/test",
        write=False,
    )

    assert out == {"status": "ok", "source": "fake"}
    assert calls == [
        (
            "cloud_review_payload",
            {
                "input_root": "runtime_data",
                "output_root": "runtime_data/test",
                "write": False,
            },
        )
    ]


def test_generate_review_readout_artifact_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_review_readout_artifact_kind"):
        index_service.generate_review_readout_artifact(artifact_kind="unknown")


def test_readout_shims_preserve_canonical_dispatcher_import_surface() -> None:
    assert top_level_shim.generate_review_readout_artifact is index_service.generate_review_readout_artifact
    assert legacy_shim.generate_review_readout_artifact is index_service.generate_review_readout_artifact
