"""set_variables 的纯逻辑与 G3 门。

G3 是"授权面"禁令的落点：连续量动作只能碰 brief 授权的面与字段种类。
"""
from __future__ import annotations

import pytest

from zemax_mcp.domain.variables import (ALL_FIELDS, authorize, expand_ranges,
                                        normalize_fields)


def test_expand_ranges_mixes_ints_and_string_ranges():
    assert expand_ranges([26, "28..31", 33]) == [26, 28, 29, 30, 31, 33]


def test_expand_ranges_dedups_preserving_order():
    assert expand_ranges(["1..3", 2, 1]) == [1, 2, 3]


def test_expand_ranges_rejects_reversed_range():
    with pytest.raises(ValueError):
        expand_ranges(["5..2"])


def test_normalize_fields_accepts_string_and_alias_case():
    assert normalize_fields("Radius") == ["radius"]


def test_normalize_fields_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_fields(["focal_length"])


def test_all_fields_include_parms():
    assert "parm1" in ALL_FIELDS and "parm8" in ALL_FIELDS


def test_authorize_passes_within_scope():
    authority = {"surfaces": [26, 27, 28], "fields": ["radius", "thickness"]}
    assert authorize([26, 28], ["radius"], authority) is None


def test_authorize_rejects_surface_out_of_scope():
    authority = {"surfaces": [26, 27], "fields": ["radius"]}
    payload = authorize([26, 30], ["radius"], authority)
    assert payload["code"] == "surface_not_authorized"
    assert payload["rejected"] == [30]


def test_authorize_rejects_field_out_of_scope():
    authority = {"surfaces": [26], "fields": ["radius"]}
    payload = authorize([26], ["parm1"], authority)
    assert payload["code"] == "field_not_authorized"
    assert payload["rejected"] == ["parm1"]


def test_authorize_without_authority_refuses():
    """未声明授权 = 拒绝（spec 的保守默认），不是放行。"""
    payload = authorize([26], ["radius"], None)
    assert payload["code"] == "authority_missing"
