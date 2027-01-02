#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""番名归一化与相似度（enrich 与站内检索共用）。

归一化会尽量消掉季数、字幕组标签、编号与标点，这样「某番 S2」「某番 第二季」
「105.某番 [字幕组]」都能落到同一个骨架上。有 zhconv 时顺带把繁体转成简体，
Bangumi 的别名里有不少繁体写法，转换后可以避免「純潔龐克」对不上「纯洁庞克」。
"""

from __future__ import annotations

import re

try:                                    # 可选依赖：没有也不影响其它逻辑
    from zhconv import convert as _zh_convert
except Exception:                       # noqa: BLE001
    _zh_convert = None

_BRACKET = re.compile(r"[\[\(（【][^\]\)）】]*[\]\)）】]")
_NUM_PREFIX = re.compile(r"^\s*\d{1,4}\s*[.\-_、 ]\s*")
# S2 / Season 2 / 第二季 / 第2期；S2 紧跟在中文后面（「殿下S2」）也要能匹配
_SEASON = re.compile(
    r"(?i)(?<![a-z0-9])(?:s\d{1,2}|season\s*\d{1,2})(?![0-9])"
    r"|第\s*[0-9一二三四五六七八九十百两]+\s*[期季部]"
)
# 与 normalize_name 不同：这里要保留具体季数，供“赛博朋克 边缘行者 S2”
# 和“赛博朋克 边缘行者2”这种续作匹配、以及 meta 缓存键区分第一季/第二季。
_SEASON_EXPLICIT = re.compile(
    r"(?i)(?<![a-z0-9])(?:s\s*(\d{1,2})|season\s*(\d{1,2}))(?![0-9])"
    r"|(?<![a-z0-9])(\d{1,2})(?:st|nd|rd|th)\s+season(?![a-z])"
    r"|第\s*([0-9一二三四五六七八九十百两]+)\s*[期季部]"
)
_BARE_SEASON = re.compile(r"(?<![0-9A-Za-z])([2-9]|[1-9][0-9])\s*$")
_CN_NUM_WORDS = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}
_NOISE = re.compile(r"[\s\-_~·・:：,，。.、!！?？/\\|+&]+")


def to_simplified(text):
    """繁体 -> 简体（可选的 zhconv；没有安装时原样返回）"""
    s = str(text or "")
    if _zh_convert:
        try:
            return _zh_convert(s, "zh-hans")
        except Exception:               # noqa: BLE001
            return s
    return s


def normalize_name(name):
    """把番名压成便于比对的骨架"""
    s = str(name or "").strip()
    s = to_simplified(s)

    stripped = _BRACKET.sub("", s)
    if stripped.strip():
        s = stripped
    else:
        # 整个标题被括号包着（例如「【我推的孩子】」）：只去掉括号本身
        s = _BRACKET.sub(lambda m: m.group(0)[1:-1], s)

    s = _NUM_PREFIX.sub("", s)
    s = _SEASON.sub("", s)
    s = _NOISE.sub("", s)
    return s.lower()


def _season_number(value):
    s = str(value or "").strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, b = s.split("十", 1)
        tens = _CN_NUM_WORDS.get(a, 1) if a else 1
        ones = _CN_NUM_WORDS.get(b, 0) if b else 0
        return tens * 10 + ones
    if "百" in s:
        a, b = s.split("百", 1)
        hundreds = _CN_NUM_WORDS.get(a, 1) if a else 1
        return hundreds * 100 + _season_number(b)
    return _CN_NUM_WORDS.get(s, 0)


def _season_info(name):
    """返回 (季数, 去掉季数后的标题)。

    normalize_name 会故意抹平季数，所以同一部番的 S1/S2 共用 meta 缓存键；
    这里给需要区分续作的调用方保留季数。无季数时默认 1。
    “赛博朋克 边缘行者2”这种裸数字结尾也按续作处理（86、22/7 这种纯数字标题除外）。
    """
    s = to_simplified(str(name or ""))
    m = _SEASON_EXPLICIT.search(s)
    if m:
        raw = next((g for g in m.groups() if g), "")
        return _season_number(raw) or 1, _SEASON_EXPLICIT.sub(" ", s)
    m = _BARE_SEASON.search(s)
    if m:
        base = s[:m.start()].strip()
        if (re.search(r"[A-Za-z\u3040-\u30ff\u3400-\u9fff]", base)
                and len(normalize_name(base)) >= 2):
            return int(m.group(1)), base
    return 1, s


def season_of(name):
    return _season_info(name)[0]


def season_base(name):
    return _season_info(name)[1]


def meta_key(name):
    """meta.json 的季数感知键；第一季保持旧键，续作单独缓存。"""
    n = season_of(name)
    if n <= 1:
        return normalize_name(name)
    base = normalize_name(season_base(name))
    return (base + "|s" + str(n)) if base else normalize_name(name)


def _bigrams(text):
    return {text[i:i + 2] for i in range(len(text) - 1)} if len(text) > 1 else set()


def name_score(a, b):
    """0~1 的相似度；优先包含关系，其次字符二元组覆盖率，最后编辑距离"""
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0

    short, long_ = (na, nb) if len(na) <= len(nb) else (nb, na)
    ratio = len(short) / len(long_)

    if short in long_:
        # 「黑猫」包含在「黑猫和魔女的课堂」里并不是匹配；短串要么足够长，
        # 要么占长串足够大比例，才算一份有效证据。
        if len(short) >= 4 or ratio >= 0.6:
            return 0.80 + 0.20 * ratio
        return min(0.55, 0.45 * ratio)

    if len(short) >= 4:
        bs, bl = _bigrams(short), _bigrams(long_)
        if bs:
            coverage = len(bs & bl) / len(bs)
            # 只靠「的快乐生活」这类通用尾巴重合不算数：要么覆盖率很高，
            # 要么短串开头的字也在长串里出现（说明不是只蹭到通用后缀）。
            if coverage >= 0.8 or (coverage >= 0.62 and short[0] in long_):
                return 0.55 + 0.35 * coverage

    import difflib
    return difflib.SequenceMatcher(None, na, nb).ratio()
