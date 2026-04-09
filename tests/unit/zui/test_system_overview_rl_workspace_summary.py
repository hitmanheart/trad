import zui.pages.system_overview_page as page


def test_build_rl_workspace_entry_summary_compacts_rl_readout() -> None:
    out = page._build_rl_workspace_entry_summary(
        rl_latest={
            "stable": {"status": "success", "metadata": {"observation_schema_version": "d1_observation_v8_sector10"}},
            "trend": {"status": "success", "metadata": {"observation_schema_version": "d1_observation_v9_sector13"}},
        },
        rl_high_budget_last={
            "status": "success",
            "_report_path": "runtime_data/tmp/rl_high_budget_training/sample.json",
            "acceptance_summary": {
                "promoted_traders": ["trend"],
            },
        },
    )

    assert out["latest_ready_trader_count"] == 2
    assert out["latest_schema"] == "d1_observation_v9_sector13"
    assert out["high_budget_status"] == "success"
    assert out["promoted_count"] == 1
    assert out["promoted_traders"] == ["trend"]
    assert out["report_path"] == "runtime_data/tmp/rl_high_budget_training/sample.json"
