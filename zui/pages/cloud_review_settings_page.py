"""
文件路径：zui/pages/cloud_review_settings_page.py
文件名：cloud_review_settings_page.py
文件职责：
- 提供云端只读归因的统一 provider 配置入口，避免多厂商 / 多模型 API 散落在不同页面；
- 支持测试连接、测试一次完整云端归因，以及人工触发正式场景归因；
- 只负责配置与状态查看，不在此页直接展示正式复盘结论正文。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from zservices.preflight.cloud_review_payload_service import (
    describe_cloud_review_scene,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)
from zservices.review.cloud_review_auto_service import run_cloud_review_auto, test_cloud_review_provider_connection
from zservices.review.cloud_review_provider_config_service import (
    CONFIG_PATH,
    build_cloud_review_provider_config_summary,
    create_cloud_review_provider_profile,
    delete_cloud_review_provider_profile,
    load_cloud_review_provider_config,
    save_cloud_review_provider_config,
    set_active_cloud_review_provider_profile,
)
from zui.base import ZBasePage


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw) if raw.strip() else None
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def _list_scene_history_rows(*, review_root: Path, scene: str, limit: int = 5) -> list[dict[str, Any]]:
    scene_dir = review_root / "cloud_review_scene_history" / str(scene or "")
    if not scene_dir.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(scene_dir.glob("*.json"), reverse=True)[: max(int(limit), 1)]:
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        primary = payload.get("primary_cause") if isinstance(payload.get("primary_cause"), dict) else {}
        rows.append(
            {
                "generated_at": str(payload.get("generated_at") or ""),
                "as_of_date": str(payload.get("as_of_date") or ""),
                "window_end": str(payload.get("window_end") or ""),
                "status": str(payload.get("status") or ""),
                "guard_grade": str(payload.get("guard_grade") or ""),
                "primary_cause": str(primary.get("summary") or primary.get("code") or ""),
                "path": str(path.as_posix()),
            }
        )
    return rows


def _scene_options() -> list[dict[str, str]]:
    return get_cloud_review_scene_catalog()


def _humanize_scene(scene: str) -> str:
    return humanize_cloud_review_scene(scene)


def _describe_scene(scene: str) -> str:
    return describe_cloud_review_scene(scene)


def _format_scene_option(scene: str) -> str:
    label = _humanize_scene(scene)
    description = _describe_scene(scene)
    return f"{label}｜{description}" if description else label


class CloudReviewSettingsPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="cloud_review_settings", title="☁️ 云端归因设置")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "说明：本页只负责配置“云端只读归因”的 provider、测试连接、测试态完整归因，以及正式人工补跑入口。"
            " 云端结果默认只读，不自动改正式交易计划 / 晋级 / 参数。"
        )
        st.subheader("场景速查（给人和 AI 一眼看懂）")
        scene_rows = []
        for item in _scene_options():
            scene = str(item.get("scene") or "")
            scene_rows.append(
                {
                    "场景代号": scene,
                    "中文名称": str(item.get("label") or scene),
                    "一句话说明": str(item.get("description") or ""),
                    "触发方式": "自动 + 手动" if str(item.get("trigger_mode") or "") == "auto_and_manual" else "手动",
                }
            )
        st.dataframe(scene_rows, use_container_width=True, hide_index=True)
        st.caption(
            "当前正式自动主线是 `governance_case`；`training_post_eval / paper_trading_window` 也已接自动触发。"
            " `live_plan_case / live_trading_window` 仍先保留人工正式触发入口，避免自动规则过早变复杂。"
        )

        config = load_cloud_review_provider_config()
        summary = build_cloud_review_provider_config_summary(config=config)
        profiles = config.get("profiles") if isinstance(config.get("profiles"), dict) else {}
        active_profile = str(config.get("active_profile") or "")
        profile_ids = list(profiles.keys())
        if not profile_ids:
            st.error("当前没有可用 provider profile。")
            return
        state_key = "cloud_review_selected_profile_id"
        selected_default = (
            str(st.session_state.get(state_key) or "")
            if str(st.session_state.get(state_key) or "") in profile_ids
            else (active_profile if active_profile in profile_ids else profile_ids[0])
        )
        active_index = profile_ids.index(selected_default) if selected_default in profile_ids else 0
        st.subheader("已保存的云端 AI")
        rows: list[dict[str, Any]] = []
        summary_profiles = summary.get("profiles") if isinstance(summary.get("profiles"), dict) else {}
        for profile_id in profile_ids:
            payload = profiles.get(profile_id) if isinstance(profiles.get(profile_id), dict) else {}
            summary_profile = (summary_profiles.get(profile_id) or {}) if isinstance(summary_profiles.get(profile_id), dict) else {}
            masked = summary_profile.get("api_key_masked")
            rows.append(
                {
                    "当前使用": "是" if profile_id == active_profile else "",
                    "profile_id": profile_id,
                    "标签": str(payload.get("label") or profile_id),
                    "provider_kind": str(payload.get("provider_kind") or ""),
                    "模型": str(payload.get("model") or ""),
                    "已启用": "是" if bool(payload.get("enabled", False)) else "否",
                    "密钥来源": str(summary_profile.get("api_key_source") or ""),
                    "密钥": str(masked or ""),
                }
            )
        st.dataframe(rows, use_container_width=True, hide_index=True)
        governance_warnings: list[str] = []
        for profile_id in profile_ids:
            summary_profile = (summary_profiles.get(profile_id) or {}) if isinstance(summary_profiles.get(profile_id), dict) else {}
            source = str(summary_profile.get("api_key_source") or "")
            env_name = str(summary_profile.get("api_key_env") or "")
            if source == "env_ref_missing" and env_name:
                governance_warnings.append(f"{profile_id}：环境变量 `{env_name}` 还没解析到真实值。")
            elif source == "env_ref_invalid" and env_name:
                governance_warnings.append(f"{profile_id}：环境变量引用 `{env_name}` 非法，请改成可用 env 名称。")
            if bool(summary_profile.get("legacy_inline_secret_present")):
                governance_warnings.append(f"{profile_id}：仍检测到旧版明文 `api_key` 历史痕迹，建议尽快保存一次完成清理。")
        if governance_warnings:
            st.warning("密钥治理提示：\n- " + "\n- ".join(governance_warnings))

        selected_profile_id = st.selectbox(
            "当前编辑的 profile",
            options=profile_ids,
            index=active_index,
            format_func=lambda x: str(((profiles.get(x) or {}) if isinstance(profiles.get(x), dict) else {}).get("label") or x),
        )
        st.session_state[state_key] = selected_profile_id
        selected_profile = profiles.get(selected_profile_id) if isinstance(profiles.get(selected_profile_id), dict) else {}

        mg1, mg2, mg3 = st.columns(3)
        with mg1:
            if st.button("设为当前正式使用", use_container_width=True, disabled=selected_profile_id == active_profile):
                saved = set_active_cloud_review_provider_profile(profile_id=selected_profile_id)
                st.success(f"已切换 active_profile -> {saved.get('active_profile')}")
                st.rerun()
        with mg2:
            new_profile_id = st.text_input("新增 profile_id", value="", key="cloud_review_new_profile_id")
        with mg3:
            new_profile_label = st.text_input("新增 profile 标签", value="", key="cloud_review_new_profile_label")
        mg4, mg5 = st.columns(2)
        with mg4:
            if st.button("新增空白 profile", use_container_width=True):
                try:
                    saved = create_cloud_review_provider_profile(
                        profile_id=new_profile_id,
                        label=new_profile_label or new_profile_id,
                    )
                    profile_ids_new = list((saved.get("profiles") or {}).keys()) if isinstance(saved.get("profiles"), dict) else []
                    st.session_state[state_key] = profile_ids_new[-1] if profile_ids_new else selected_profile_id
                    st.success("已新增空白 profile。")
                    st.rerun()
                except Exception as exc:
                    st.error(f"新增失败：{exc}")
        with mg5:
            if st.button("复制当前 profile", use_container_width=True):
                try:
                    saved = create_cloud_review_provider_profile(
                        profile_id=new_profile_id,
                        label=new_profile_label or f"{str(selected_profile.get('label') or selected_profile_id)} 副本",
                        template_profile_id=selected_profile_id,
                    )
                    profile_ids_new = list((saved.get("profiles") or {}).keys()) if isinstance(saved.get("profiles"), dict) else []
                    st.session_state[state_key] = profile_ids_new[-1] if profile_ids_new else selected_profile_id
                    st.success("已复制当前 profile。")
                    st.rerun()
                except Exception as exc:
                    st.error(f"复制失败：{exc}")
        mg6, mg7 = st.columns(2)
        with mg6:
            can_delete_current = len(profile_ids) > 1
            if st.button("删除当前 profile", use_container_width=True, disabled=not can_delete_current):
                try:
                    deleted = delete_cloud_review_provider_profile(profile_id=selected_profile_id)
                    next_profile_ids = (
                        list((deleted.get("profiles") or {}).keys())
                        if isinstance(deleted.get("profiles"), dict)
                        else []
                    )
                    st.session_state[state_key] = str(deleted.get("active_profile") or (next_profile_ids[0] if next_profile_ids else ""))
                    st.success(f"已删除 profile：{selected_profile_id}")
                    st.rerun()
                except Exception as exc:
                    st.error(f"删除失败：{exc}")
        with mg7:
            if not len(profile_ids) > 1:
                st.caption("至少保留 1 个 provider profile，最后一个不能删除。")
            elif selected_profile_id == active_profile:
                st.caption("删除当前正式使用的 profile 后，会自动切换到其余可用 profile。")
            else:
                st.caption("删除非当前正式 profile，不影响 active_profile。")

        st.caption(
            f"当前正式使用：`{active_profile}`；当前编辑：`{selected_profile_id}`。"
            " 保存编辑不会自动切换正式使用的 provider。"
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            auto_send_enabled = st.checkbox(
                "启用自动发送",
                value=bool(config.get("auto_send_enabled", False)),
                help="开启后，scheduler 在认知层产物就绪后会自动尝试调用云端 AI。",
            )
        with c2:
            history_keep_limit = st.number_input(
                "归因历史保留条数",
                min_value=1,
                max_value=500,
                value=int(config.get("history_keep_limit") or 100),
                step=1,
            )
        with c3:
            st.caption("配置文件")
            st.code(str(summary.get("config_path") or CONFIG_PATH.as_posix()))

        enabled = st.checkbox(
            "当前 profile 可用",
            value=bool(selected_profile.get("enabled", False)),
            key=f"cloud_review_enabled_{selected_profile_id}",
        )
        provider_kind = st.selectbox(
            "provider_kind",
            options=["openai_responses", "anthropic_messages"],
            index=0 if str(selected_profile.get("provider_kind") or "") != "anthropic_messages" else 1,
            key=f"cloud_review_kind_{selected_profile_id}",
        )
        label = st.text_input(
            "profile 标签",
            value=str(selected_profile.get("label") or ""),
            key=f"cloud_review_label_{selected_profile_id}",
        )
        base_url = st.text_input(
            "Base URL",
            value=str(selected_profile.get("base_url") or ""),
            key=f"cloud_review_base_url_{selected_profile_id}",
        )
        model = st.text_input(
            "模型名称",
            value=str(selected_profile.get("model") or ""),
            key=f"cloud_review_model_{selected_profile_id}",
        )
        timeout_seconds = st.number_input(
            "超时秒数",
            min_value=5,
            max_value=300,
            value=int(selected_profile.get("timeout_seconds") or 45),
            step=1,
            key=f"cloud_review_timeout_{selected_profile_id}",
        )
        api_key_env = st.text_input(
            "API Key 环境变量名",
            value=str(selected_profile.get("api_key_env") or ""),
            key=f"cloud_review_api_key_env_{selected_profile_id}",
        )
        summary_profile = (
            ((summary.get("profiles") or {}).get(selected_profile_id) or {})
            if isinstance(summary.get("profiles"), dict)
            else {}
        )
        masked = summary_profile.get("api_key_masked")
        if masked:
            st.caption(
                f"当前解析到的密钥掩码：`{masked}`"
                f"（来源：{str(summary_profile.get('api_key_source') or 'unknown')}）"
            )
        source = str(summary_profile.get("api_key_source") or "")
        if source == "env_ref_missing" and str(api_key_env or "").strip():
            st.warning(
                f"当前 profile 只保存了环境变量名 `{str(api_key_env).strip()}`，"
                "但运行时还没解析到真实值。请把真实 API Key 放到 `.env` 或容器环境变量。"
            )
        elif source == "env_ref_invalid" and str(api_key_env or "").strip():
            st.error(f"当前环境变量名 `{str(api_key_env).strip()}` 非法，请改成标准 env 名称。")
        st.caption("这里填写环境变量名，不填写真实 API Key；真实值应放 `.env` 或容器环境变量。")
        if bool(selected_profile.get("api_key")):
            st.warning(
                "检测到旧版明文 `api_key` 历史配置。请把真实值迁到 `.env`，"
                "保存本页后会按新规则只保留 `api_key_env` 引用。"
            )

        if st.button("保存配置", type="primary", use_container_width=True):
            saved = save_cloud_review_provider_config(
                active_profile=active_profile,
                auto_send_enabled=bool(auto_send_enabled),
                history_keep_limit=int(history_keep_limit),
                profiles={
                    selected_profile_id: {
                        "label": label,
                        "provider_kind": provider_kind,
                        "base_url": base_url,
                        "api_key_env": api_key_env,
                        "model": model,
                        "timeout_seconds": int(timeout_seconds),
                        "enabled": bool(enabled),
                    }
                },
            )
            st.success("当前 profile 配置已保存。")
            st.caption(f"active_profile={saved.get('active_profile')} auto_send_enabled={saved.get('auto_send_enabled')}")

        tc1, tc2 = st.columns(2)
        scene_values = _scene_options()
        selected_test_scene = st.selectbox(
            "测试归因场景",
            options=[str(item.get("scene") or "") for item in scene_values],
            format_func=_format_scene_option,
            index=0,
            key="cloud_review_test_scene",
        )
        st.caption(f"测试场景说明：{_describe_scene(selected_test_scene)}")
        with tc1:
            if st.button("测试连接", use_container_width=True):
                result = test_cloud_review_provider_connection(force_profile_id=selected_profile_id)
                if str(result.get("status") or "") == "ok":
                    st.success("测试连接成功。")
                else:
                    st.error(f"测试连接失败：{str(result.get('status') or 'unknown')}")
                st.json(result)
        with tc2:
            if st.button("测试一次完整云端归因", use_container_width=True):
                result = run_cloud_review_auto(
                    output_root=Path("runtime_data") / "test",
                    review_scene=selected_test_scene,
                    producer_task_type=resolve_cloud_review_producer_task_type(selected_test_scene),
                    force=True,
                )
                if str(result.get("status") or "") == "ok":
                    st.success("测试态完整云端归因成功。")
                else:
                    st.warning(f"测试态完整云端归因状态：{str(result.get('status') or 'unknown')}")
                st.json(result)

        st.subheader("正式触发入口（把结果沉淀到正式目录）")
        formal_scene = st.selectbox(
            "正式触发场景",
            options=[str(item.get("scene") or "") for item in scene_values],
            format_func=_format_scene_option,
            index=0,
            key="cloud_review_formal_scene",
        )
        st.caption(f"正式场景说明：{_describe_scene(formal_scene)}")
        if formal_scene == "governance_case":
            st.info("这个场景本来就会随 scheduler 正式自动主线生成；这里的按钮主要用于人工补跑或立即刷新。")
        elif formal_scene in {"training_post_eval", "paper_trading_window"}:
            st.info("这两个场景是当前最推荐补进正式入口的场景：一个看训练值不值，一个看模拟交易有没有开始稳定。")
        else:
            st.info("这两个场景也已开放正式手动触发，但当前先不默认跟随 scheduler 自动跑，避免自动规则过早变复杂。")
        if st.button("正式触发一次云端归因", type="primary", use_container_width=True):
            result = run_cloud_review_auto(
                review_scene=formal_scene,
                producer_task_type=resolve_cloud_review_producer_task_type(formal_scene),
                force=True,
            )
            if str(result.get("status") or "") == "ok":
                st.success("正式态云端归因触发成功。")
            else:
                st.warning(f"正式态云端归因状态：{str(result.get('status') or 'unknown')}")
            st.json(result)

        st.subheader("正式结果入口（给未来 AI 继续读）")
        st.code("runtime_data/review/cloud_review_last.json")
        st.code("runtime_data/review/cloud_review_history/*.json")
        st.code("runtime_data/review/cloud_review_scene_last/<scene>.json")
        st.code("runtime_data/review/cloud_review_scene_history/<scene>/*.json")

        st.subheader("最近状态")
        formal_delivery = _read_json(Path("runtime_data") / "review" / "cloud_review_delivery_last.json")
        formal_cloud_review = _read_json(Path("runtime_data") / "review" / "cloud_review_last.json")
        test_delivery = _read_json(Path("runtime_data") / "test" / "review" / "cloud_review_delivery_last.json")
        cc1, cc2 = st.columns(2)
        with cc1:
            st.caption("正式态最近状态")
            if isinstance(formal_delivery, dict):
                st.json(formal_delivery)
            else:
                st.info("暂无正式态 delivery 状态。")
        with cc2:
            st.caption("测试态最近状态")
            if isinstance(test_delivery, dict):
                st.json(test_delivery)
            else:
                st.info("暂无测试态 delivery 状态。")

        st.subheader("最新正式云端归因摘要")
        if isinstance(formal_cloud_review, dict):
            st.caption(
                " / ".join(
                    [
                        f"scene={_humanize_scene(str(formal_cloud_review.get('review_scene') or ''))}",
                        f"evidence={str(formal_cloud_review.get('evidence_level') or '-')}",
                        f"guard={str(formal_cloud_review.get('guard_grade') or '-')}",
                        f"as_of={str(formal_cloud_review.get('as_of_date') or '-')}",
                    ]
                )
            )
            scene_desc = _describe_scene(str(formal_cloud_review.get("review_scene") or ""))
            if scene_desc:
                st.caption(f"场景说明：{scene_desc}")
            primary = formal_cloud_review.get("primary_cause") if isinstance(formal_cloud_review.get("primary_cause"), dict) else {}
            if str(primary.get("summary") or "").strip():
                st.write(f"- 主因：{str(primary.get('summary') or '')}")
            for item in list(formal_cloud_review.get("attribution_breakdown") or [])[:3]:
                if not isinstance(item, dict):
                    continue
                st.write(
                    f"- 归因：{str(item.get('summary') or item.get('code') or '')}"
                    f"（weight={str(item.get('weight') or '-')})"
                )
            for rec in list(formal_cloud_review.get("recommendations") or [])[:3]:
                if str(rec).strip():
                    st.write(f"- 建议：{str(rec)}")
        else:
            st.info("暂无正式云端归因正文。")

        st.subheader("按场景查看最近历史（给未来 AI 连续看演化）")
        review_root = Path("runtime_data") / "review"
        selected_history_scene = st.selectbox(
            "查看哪个场景的历史",
            options=[str(item.get("scene") or "") for item in scene_values],
            format_func=_format_scene_option,
            index=0,
            key="cloud_review_history_scene",
        )
        st.caption(f"场景说明：{_describe_scene(selected_history_scene)}")
        st.caption(f"场景 latest：`runtime_data/review/cloud_review_scene_last/{selected_history_scene}.json`")
        st.caption(f"场景 history：`runtime_data/review/cloud_review_scene_history/{selected_history_scene}/*.json`")
        scene_last = _read_json(review_root / "cloud_review_scene_last" / f"{selected_history_scene}.json")
        if isinstance(scene_last, dict):
            st.write(
                "- 当前 latest："
                + " / ".join(
                    [
                        f"status={str(scene_last.get('status') or '-')}",
                        f"as_of={str(scene_last.get('as_of_date') or '-')}",
                        f"window_end={str(scene_last.get('window_end') or '-')}",
                        f"guard={str(scene_last.get('guard_grade') or '-')}",
                    ]
                )
            )
        else:
            st.info("该场景还没有 latest 结果。")

        scene_history_rows = _list_scene_history_rows(review_root=review_root, scene=selected_history_scene, limit=5)
        if scene_history_rows:
            st.caption("最近 5 次场景归因摘要")
            st.dataframe(scene_history_rows, use_container_width=True, hide_index=True)
        else:
            st.info("该场景还没有历史记录。")

        receipt = _read_json(review_root / "cloud_review_auto_scene_receipts" / f"{selected_history_scene}.json")
        if isinstance(receipt, dict):
            st.caption(
                "自动触发回执："
                + " / ".join(
                    [
                        f"source_signature={str(receipt.get('source_signature') or '-')}",
                        f"result_status={str(receipt.get('result_status') or '-')}",
                        f"result_window_end={str(receipt.get('result_window_end') or '-')}",
                    ]
                )
            )
        else:
            st.caption("自动触发回执：该场景暂未形成自动触发回执，可能还没自动跑过。")


__all__ = ["CloudReviewSettingsPage"]
