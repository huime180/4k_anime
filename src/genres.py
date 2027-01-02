#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bangumi 标签 -> 站内动漫类型（用于首页筛选面板）

Bangumi 的 tags 里除了类型，还有放送时间、制作公司、改编来源等。
这里只保留常见的动漫类型，并把同义写法归并成同一个选项。
"""

from __future__ import annotations

GENRE_ALIASES = {
    "热血": ("热血",),
    "冒险": ("冒险",),
    "奇幻": ("奇幻", "魔幻"),
    "科幻": ("科幻", "SF"),
    "机战": ("机战", "机甲"),
    "恋爱": ("恋爱", "爱情"),
    "校园": ("校园",),
    "日常": ("日常",),
    "搞笑": ("搞笑", "喜剧"),
    "治愈": ("治愈", "温馨"),
    "致郁": ("致郁",),
    "悬疑": ("悬疑", "推理", "侦探"),
    "推理": ("推理", "悬疑", "侦探"),
    "惊悚": ("惊悚", "恐怖", "猎奇"),
    "恐怖": ("恐怖", "惊悚", "猎奇"),
    "战斗": ("战斗", "格斗"),
    "战争": ("战争",),
    "历史": ("历史",),
    "音乐": ("音乐", "乐队"),
    "偶像": ("偶像",),
    "运动": ("运动", "体育", "竞技"),
    "竞技": ("竞技", "运动", "体育"),
    "美食": ("美食",),
    "职场": ("职场", "社畜"),
    "犯罪": ("犯罪",),
    "武侠": ("武侠",),
    "魔法": ("魔法",),
    "异世界": ("异世界",),
    "转生": ("转生",),
    "穿越": ("穿越",),
    "后宫": ("后宫",),
    "百合": ("百合", "轻百合"),
    "耽美": ("耽美", "BL"),
    "乙女向": ("乙女向", "乙女"),
    "少年向": ("少年向", "少年"),
    "少女向": ("少女向", "少女"),
    "青年向": ("青年向", "青年"),
    "超能力": ("超能力",),
    "吸血鬼": ("吸血鬼",),
    "妖怪": ("妖怪", "幽灵"),
    "神话": ("神话",),
    "游戏": ("游戏",),
    "时间旅行": ("时间旅行",),
    "虚拟现实": ("虚拟现实",),
    "赛博朋克": ("赛博朋克",),
    "魔法少女": ("魔法少女",),
    "特摄": ("特摄",),
    "励志": ("励志",),
    "群像": ("群像",),
    "单元剧": ("单元剧",),
    "宠物": ("宠物",),
    "亲子": ("亲子", "育儿"),
}

_ALIAS_TO_CANON = {
    alias.lower(): canon
    for canon, aliases in GENRE_ALIASES.items()
    for alias in aliases
}


def _tag_names(tags):
    for tag in tags or []:
        name = tag.get("name") if isinstance(tag, dict) else tag
        name = str(name or "").strip()
        if name:
            yield name


def extract_genres(tags, limit=8):
    """把 Bangumi 原始 tags 转成用「、」连接的站内类型，最多 limit 个"""
    out = []
    for name in _tag_names(tags):
        canon = _ALIAS_TO_CANON.get(name.lower())
        if canon and canon not in out:
            out.append(canon)
        if len(out) >= limit:
            break
    return "、".join(out)


def tag_names(tags, limit=20):
    """保留前 limit 个原始标签名，方便以后调整类型白名单时不用重新抓取"""
    out = []
    for name in _tag_names(tags):
        if name not in out:
            out.append(name)
        if len(out) >= limit:
            break
    return "、".join(out)
