import json
import os

import pandas as pd
import streamlit as st

st.set_page_config(page_title="数据质量报告", layout="wide")

st.title("数据质量报告")


def get_latest_report(report_dir="data_cache/quality_reports"):
    """Finds the latest data quality report in the specified directory."""
    if not os.path.exists(report_dir):
        return None

    files = [os.path.join(report_dir, f) for f in os.listdir(report_dir) if f.endswith(".json")]

    if not files:
        return None

    return max(files, key=os.path.getctime)


def load_report_data(report_path):
    """Loads the data from a JSON report file."""
    try:
        with open(report_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        st.error(f"加载报告失败: {e}")
        return None


def display_summary(summary):
    """Displays the summary section of the report."""
    st.header("报告摘要")
    if not summary:
        st.warning("报告中无摘要信息。")
        return

    cols = st.columns(4)
    cols[0].metric("总行数", summary.get("total_rows", "N/A"))
    cols[1].metric("总字段数", summary.get("total_fields", "N/A"))
    cols[2].metric("缺失率", f"{summary.get('missing_ratio', 0):.2%}")
    cols[3].metric("异常值率", f"{summary.get('outlier_ratio', 0):.2%}")


def display_detail_section(title, data, columns_to_display=None):
    """Generic function to display a detail section with a title and data."""
    with st.expander(f"{title} (共 {len(data)} 条记录)", expanded=False):
        if not data:
            st.info("无相关数据。")
            return

        # If data is a list of dicts, convert to DataFrame
        if isinstance(data, list):
            df = pd.DataFrame(data)
        elif isinstance(data, dict):
            df = pd.DataFrame([data])
        else:
            st.write(data)
            return

        if columns_to_display:
            df = df[columns_to_display]

        st.dataframe(df)


# --- Main Application ---
report_file = get_latest_report()

if not report_file:
    st.warning("未找到数据质量报告。请先运行数据处理流程。")
else:
    st.success(f"成功加载最新报告: `{report_file}`")
    report_data = load_report_data(report_file)

    if report_data:
        summary = report_data.get("summary")
        display_summary(summary)

        st.divider()

        # Display detailed sections
        display_detail_section("初始状态", report_data.get("initial_state", {}))
        display_detail_section("最终状态", report_data.get("final_state", {}))
        display_detail_section("重复值检测", report_data.get("duplicates_detected", []))
        display_detail_section(
            "缺失值处理",
            report_data.get("missing_values_handled", []),
        )
        display_detail_section(
            "异常值处理",
            report_data.get("outliers_detected", []),
        )
