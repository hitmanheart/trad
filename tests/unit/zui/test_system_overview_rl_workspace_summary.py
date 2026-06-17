import zui.pages.system_overview_page as page
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def test_build_rl_workspace_entry_summary_compacts_rl_readout() -> None:
    out = page._build_rl_workspace_entry_summary(
        rl_latest={
            "stable": {"status": "success", "metadata": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL}},
            "trend": {"status": "success", "metadata": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL}},
        },
        rl_manual_compat_last={
            "status": "success",
            "_report_path": "runtime_data/tmp/rl_high_budget_training/sample.json",
            "acceptance_summary": {
                "promoted_traders": ["trend"],
            },
        },
    )

    assert out["latest_ready_trader_count"] == 2
    assert out["latest_schema"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert out["high_budget_status"] == "success"
    assert out["manual_compat_status"] == "success"
    assert out["manual_training_status"] == "success"
    assert out["promoted_count"] == 1
    assert out["promoted_traders"] == ["trend"]
    assert out["manual_training_report_path"] == "runtime_data/tmp/rl_high_budget_training/sample.json"
    assert out["report_path"] == "runtime_data/tmp/rl_high_budget_training/sample.json"
