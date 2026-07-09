"""
文件路径：tests/unit/trad_data/test_source_loader_type_boundaries.py
文件名：test_source_loader_type_boundaries.py
文件职责：保护 trad_data 外部 source loader 的稳定配置/readout 边界不要退回开放动态类型。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_args, get_origin, get_type_hints

from trad_data.sources.baostock.baostock_loader import BaostockLoader
from trad_data.sources.local.local_loader import JsonDict, LocalLoader
from trad_data.sources.tushare.tushare_config import resolve_tushare_token
from trad_data.sources.tushare.tushare_loader_heavy_mixin import (
    TushareLoaderHeavyMixin,
    TushareShareCapitalApi,
)
from trad_data.sources.tushare.unified_mapper import TushareUnifiedMapper


def test_tushare_token_config_annotation_uses_mapping_object() -> None:
    config_hint = get_type_hints(resolve_tushare_token)["config"]
    config_args = get_args(config_hint)

    assert type(None) in config_args
    mapping_hint = next(arg for arg in config_args if arg is not type(None))
    assert get_origin(mapping_hint) is Mapping
    assert get_args(mapping_hint) == (str, object)


def test_tushare_mapper_field_spec_annotation_is_explicit() -> None:
    field_spec_hint = get_type_hints(TushareUnifiedMapper.standardize_dataframe)["field_spec"]
    args = set(get_args(field_spec_hint))

    assert Mapping[str, str] in args
    assert list[str] in args


def test_tushare_heavy_mixin_sdk_boundary_uses_protocol_and_object() -> None:
    hints = get_type_hints(TushareLoaderHeavyMixin)

    assert hints["pro"] == TushareShareCapitalApi
    assert hints["pro_api"] is object


def test_local_loader_data_info_annotation_uses_json_dict() -> None:
    hints = get_type_hints(LocalLoader.get_data_info)

    assert hints["return"] == JsonDict


def test_baostock_loader_dynamic_boundaries_use_object() -> None:
    hints_init = get_type_hints(BaostockLoader.__init__)
    hints_index_daily = get_type_hints(BaostockLoader.load_index_daily)

    assert hints_init["cfg"] is object
    assert hints_index_daily["kwargs"] is object
