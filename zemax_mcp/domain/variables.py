"""连续量变量设置的纯逻辑：字段归一 + G3 授权面门。

G3（spec §5）：``set_variables`` 只能碰 ``brief.authority.continuous`` 里的面，
且字段种类必须在授权内。P1 阶段 brief 尚未落地，所以 authority 由调用方显式
传入（P2 接 brief 后改从 brief 读，签名不变）。
"""
from __future__ import annotations

BASE_FIELDS = ("radius", "thickness", "conic")
PARM_FIELDS = tuple(f"parm{n}" for n in range(1, 9))
ALL_FIELDS = BASE_FIELDS + PARM_FIELDS


def normalize_fields(fields) -> list[str]:
    """把 ['radius','thickness'] / 'radius' / 含别名 统一成合法字段列表。"""
    if fields is None:
        return list(BASE_FIELDS)
    if isinstance(fields, str):
        fields = [fields]
    if not isinstance(fields, (list, tuple)) or not fields:
        raise ValueError("fields 必须是非空字符串数组")
    out: list[str] = []
    for item in fields:
        name = str(item).strip().lower()
        if name not in ALL_FIELDS:
            raise ValueError(f"不支持的字段 {item!r}；可用：{list(ALL_FIELDS)}")
        if name not in out:
            out.append(name)
    return out


def normalize_surfaces(surfaces) -> list[int]:
    if isinstance(surfaces, int) and not isinstance(surfaces, bool):
        surfaces = [surfaces]
    if not isinstance(surfaces, (list, tuple)) or not surfaces:
        raise ValueError("surfaces 必须是非空整数数组")
    out: list[int] = []
    for item in surfaces:
        if isinstance(item, bool) or not isinstance(item, int) or item < 0:
            raise ValueError(f"面号必须是非负整数：{item!r}")
        if item not in out:
            out.append(item)
    return out


def expand_ranges(surfaces) -> list[int]:
    """支持 [26, "26..32", 33] 这种混写；"a..b" 展开为闭区间。"""
    if isinstance(surfaces, int) and not isinstance(surfaces, bool):
        surfaces = [surfaces]
    if not isinstance(surfaces, (list, tuple)) or not surfaces:
        raise ValueError("surfaces 必须是非空数组")
    out: list[int] = []
    for item in surfaces:
        if isinstance(item, str) and ".." in item:
            low, _, high = item.partition("..")
            try:
                start, stop = int(low), int(high)
            except ValueError as exc:
                raise ValueError(f"区间写法应为 'a..b'：{item!r}") from exc
            if start > stop:
                raise ValueError(f"区间起点大于终点：{item!r}")
            values = range(start, stop + 1)
        elif isinstance(item, bool) or not isinstance(item, int):
            raise ValueError(f"面号必须是整数或 'a..b'：{item!r}")
        else:
            values = (item,)
        for value in values:
            if value < 0:
                raise ValueError(f"面号不能为负：{value}")
            if value not in out:
                out.append(value)
    return out


def authorize(surfaces: list[int], fields: list[str],
              authority: dict | None) -> dict | None:
    """G3：越出授权返回拒绝 payload，否则返回 None。

    authority = {"surfaces": [26, 32], "fields": ["radius", "thickness"]}
    authority 为 None 表示"未声明授权"——按 spec 的保守默认：拒绝，并要求显式给。
    """
    if authority is None:
        return {"code": "authority_missing",
                "message": "未提供 authority（授权面与字段）；set_variables 拒绝执行",
                "fix": "传 authority={'surfaces': [...], 'fields': [...]}，"
                       "P2 起由 brief.authority.continuous 提供。"}
    allowed_surfaces = set(authority.get("surfaces") or [])
    allowed_fields = set(str(f) for f in (authority.get("fields") or ALL_FIELDS))
    bad_surfaces = [s for s in surfaces if s not in allowed_surfaces]
    bad_fields = [f for f in fields if f not in allowed_fields]
    if bad_surfaces:
        return {"code": "surface_not_authorized",
                "message": f"面 {bad_surfaces} 不在授权范围内",
                "fix": "只对授权面设变量；需要改其他面先走结构/范围提案。",
                "allowed": sorted(allowed_surfaces), "rejected": bad_surfaces}
    if bad_fields:
        return {"code": "field_not_authorized",
                "message": f"字段 {bad_fields} 不在授权范围内",
                "fix": "授权字段只含连续量的子集；parm1..8 需单独授权。",
                "allowed": sorted(allowed_fields), "rejected": bad_fields}
    return None
