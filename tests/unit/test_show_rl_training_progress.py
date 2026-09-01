"""
文件路径：tests/unit/test_show_rl_training_progress.py
文件名：test_show_rl_training_progress.py
文件职责：
- 验证 `tools/show_rl_training_progress.py` 在读取运行期进度文件时，
  会结合 `active_training_tasks.json` 给出"当前活跃 / 历史残留"事实提示，
  避免把旧进度误判成后台仍在训练。
"""

import sys
from pathlib import Path
from typing import Any, cast

import tools.show_rl_training_progress as show_progress


def test_render_with_runtime_context_marks_terminal_progress_as_history(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_path = Path("runtime_data/tmp/rl_training_progress/run_done.json")
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    obj = {
        "status": "success",
        "run_id": "run_done",
        "trader_type": "stable",
        "stage": "eval",
        "overall": {"timesteps_done": 100, "timesteps_total": 100},
        "stage_progress": {"timesteps_done": 20, "timesteps_total": 20, "eta_sec": 0},
        "manifest_path": "runtime_data/training_runs/run_done/manifest.json",
    }
    progress_path.write_text(f"{cast(Any, show_progress).json.dumps(obj, ensure_ascii=False)}\n", encoding="utf-8")
    monkeypatch.setattr(show_progress, "_list_active_rl_training_tasks", lambda: [])

    line = show_progress._render_with_runtime_context(obj=obj, path=progress_path)

    assert "事实判断=当前无活跃RL训练" in line
    assert "以下为最近一次历史进度" in line
    assert "progress_path=runtime_data/tmp/rl_training_progress/run_done.json" in line


def test_render_with_runtime_context_marks_running_progress_without_active_task_as_stale(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_path = Path("runtime_data/tmp/rl_training_progress/run_running.json")
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    obj = {
        "status": "running",
        "run_id": "run_running",
        "trader_type": "trend",
        "stage": "stage1",
        "overall": {"timesteps_done": 50, "timesteps_total": 100},
        "stage_progress": {"timesteps_done": 50, "timesteps_total": 100, "eta_sec": 120},
        "manifest_path": "runtime_data/training_runs/run_running/manifest.json",
    }
    progress_path.write_text(f"{cast(Any, show_progress).json.dumps(obj, ensure_ascii=False)}\n", encoding="utf-8")
    monkeypatch.setattr(show_progress, "_list_active_rl_training_tasks", lambda: [])

    line = show_progress._render_with_runtime_context(obj=obj, path=progress_path)

    assert "事实判断=当前无活跃RL训练" in line
    assert "该progress文件疑似历史残留" in line


def test_render_with_runtime_context_surfaces_active_training_fact(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_path = Path("runtime_data/tmp/rl_training_progress/run_live.json")
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    obj = {
        "status": "running",
        "run_id": "run_live",
        "trader_type": "explorer",
        "stage": "stage2",
        "overall": {"timesteps_done": 80, "timesteps_total": 200},
        "stage_progress": {"timesteps_done": 30, "timesteps_total": 60, "eta_sec": 180},
        "manifest_path": "runtime_data/training_runs/run_live/manifest.json",
    }
    monkeypatch.setattr(
        show_progress,
        "_list_active_rl_training_tasks",
        lambda: [
            {
                "job_key": "rl_formal_training",
                "status": "running",
                "targets": ["explorer", "stable"],
                "active_traders": ["explorer"],
            }
        ],
    )

    line = show_progress._render_with_runtime_context(obj=obj, path=progress_path)

    assert "事实判断=当前存在活跃RL训练" in line
    assert "job=rl_formal_training|targets=explorer,stable|active=explorer" in line


def test_main_without_progress_file_returns_clean_missing_result(
    tmp_path: Path,
    monkeypatch: Any,
    capsys: Any,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(show_progress, "_auto_pick_path", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_progress.py"])

    assert show_progress.main() == 2
    assert "自动搜索无结果" in capsys.readouterr().out


def test_main_rejects_directory_as_progress_path(
    tmp_path: Path,
    monkeypatch: Any,
    capsys: Any,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_dir = Path("runtime_data/tmp/rl_training_progress")
    progress_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_progress.py", "--path", str(progress_dir)])

    assert show_progress.main() == 2
    assert "不是文件" in capsys.readouterr().out
