#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
4k_anime · 表格同步
===================
从在线表格 (Luckysheet 结构) 拉取数据，解析成「分类 -> 子分类 -> 条目」的影视清单，
输出 data/anime.json。

表格结构说明（实测）:
  * sheets[0].celldata    : [{r, c, v}]，值为字符串；合并单元格只存锚点，其余格 v 为 {"mc":{...}}
  * sheets[0].config.merge: {"r_c": {r, c, rs, cs}} 合并区域，用于把空值回溯到锚点
  * sheets[0].hyperlink   : {"r_c": {linkAddress: ...}} 真正的网盘分享链接
  * 表格横向分 3 个数据块，每块 4 列: 资源名称 / 使用模型 / 分辨率 / 网盘链接
        列 0-3   -> 每周更新（整季合集，多部番共用一个分享链接）
        列 5-8   -> TV动画合集（每行独立链接）
        列 10-13 -> 其余群友资源合集（每行独立链接）
  * 表格顶部还有「昨日更新 / 今日更新」说明；B 站 up 主来源在网页里静态固定。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import doc2  # noqa: E402
from names import normalize_name, season_base, season_of, to_simplified  # noqa: E402
from source_utils import assign_share_counts  # noqa: E402

TABLE_ID = os.environ.get("TABLE_ID", "ec61d240-3e96-4f2e-8ced-65b52608303e")
TABLE_API = os.environ.get("TABLE_API", "https://duhai.291277.xyz/api/sheets/" + TABLE_ID)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT_FILE = os.path.join(DATA_DIR, "anime.json")

# 三个数据块的列偏移与分类名
BLOCKS = [
    {"base": 0, "link_col": 3, "category": "每周更新"},
    {"base": 5, "link_col": 8, "category": "TV动画合集"},
    {"base": 10, "link_col": 13, "category": "其余群友资源合集"},
]
# 「每周更新」块里除了季度档，还混着已完结的专题合集（Type-Moon、京都动画、高达、剧场版…）
_SEASON_GROUP = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月|番剧合集")

# 首个数据行（第 9 行是表头「资源名称/使用模型/分辨率/夸克网盘」，第 10 行是块标题）
FIRST_DATA_ROW = 11

# 网盘类型识别
DRIVE_RULES = [
    ("quark", ("pan.quark.cn", "drive.quark.cn")),
    ("pikpak", ("mypikpak.com", "pikpak.com")),
    ("aliyun", ("aliyundrive.com", "alipan.com")),
    ("cloud189", ("cloud.189.cn",)),
    ("baidu", ("pan.baidu.com",)),
    ("uc", ("drive.uc.cn",)),
]
DRIVE_NAMES = {
    "quark": "夸克", "pikpak": "PikPak", "aliyun": "阿里云盘",
    "cloud189": "天翼云盘", "baidu": "百度网盘", "uc": "UC网盘", "other": "其他",
}

VIDEO_EXT = (".mp4", ".mkv", ".ts", ".m2ts", ".avi", ".flv", ".webm",
             ".mov", ".wmv", ".rmvb", ".mpg", ".mpeg", ".iso")


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def http_get(url, timeout=40, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def detect_drive(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "other"
    for drive, hosts in DRIVE_RULES:
        if any(h in host for h in hosts):
            return drive
    return "other"


def quark_pwd_id(url):
    """从 https://pan.quark.cn/s/xxxx 取出 pwd_id"""
    if not url:
        return ""
    m = re.search(r"/s/([0-9a-zA-Z]+)", url)
    return m.group(1) if m else ""


def make_id(*parts):
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- #
# 表格解析
# --------------------------------------------------------------------------- #
class Sheet:
    """把 Luckysheet 的 celldata / merge / hyperlink 展开成二维可查询视图。"""

    def __init__(self, sheet):
        self.row_count = int(sheet.get("row") or 0)
        self.col_count = int(sheet.get("column") or 0)
        self._grid = {}
        self._anchor = {}
        self._merges = []
        self._links = {}

        for cell in sheet.get("celldata") or []:
            value = cell.get("v")
            if isinstance(value, dict):        # 合并单元格占位 {"mc": {...}}
                value = value.get("v")
            if value in (None, ""):
                continue
            self._grid[(int(cell["r"]), int(cell["c"]))] = str(value)

        merge_map = (sheet.get("config") or {}).get("merge") or {}
        for key in merge_map:
            m = merge_map[key]
            r0, c0 = int(m["r"]), int(m["c"])
            rs, cs = int(m.get("rs") or 1), int(m.get("cs") or 1)
            self._merges.append((r0, c0, rs, cs))
            for r in range(r0, r0 + rs):
                for c in range(c0, c0 + cs):
                    self._anchor[(r, c)] = (r0, c0)

        # hyperlink 的键是 "行_列" 字符串，统一转成 (r, c) 元组，与 _grid 的键型一致
        for key, hl in (sheet.get("hyperlink") or {}).items():
            addr = (hl or {}).get("linkAddress") or ""
            if not addr:
                continue
            try:
                parts = str(key).split("_")
                self._links[(int(parts[0]), int(parts[1]))] = addr
            except (ValueError, IndexError):
                continue

    def _lookup(self, table, r, c):
        anchor = self._anchor.get((r, c), (r, c))
        for key in ((r, c), anchor):
            if key in table:
                return table[key]
        return None

    def merge_span(self, r, c):
        """返回 (r,c) 所在合并区域的跨列数；未合并且单格返回 1"""
        for (r0, c0, rs, cs) in self._merges:
            if r0 <= r < r0 + rs and c0 <= c < c0 + cs:
                return cs
        return 1

    def value(self, r, c):
        return self._lookup(self._grid, r, c) or ""

    def link(self, r, c):
        return self._lookup(self._links, r, c) or ""


def assign_type_ids(categories, items):
    """重算顶层分类、子分类 type_id 和 classes，并回填 item 的 type 字段。"""
    classes = []
    for idx, cat in enumerate(categories, start=1):
        cat["type_id"] = idx
        classes.append({"type_id": idx, "type_name": cat["name"], "type_pid": 0})
    next_id = len(categories) + 1
    for cat in categories:
        for group in cat["groups"]:
            if not group["name"]:
                group["type_id"] = cat["type_id"]
                continue
            group["type_id"] = next_id
            classes.append({"type_id": next_id, "type_name": group["name"],
                            "type_pid": cat["type_id"]})
            next_id += 1
    by_id = {it["id"]: it for it in items}
    for cat in categories:
        for group in cat["groups"]:
            for iid in group["items"]:
                it = by_id.get(iid)
                if it:
                    it["type_id"] = group["type_id"]
                    it["type_id_top"] = cat["type_id"]
    return classes, by_id


def parse_sheet(sheet):
    """把表格解析为分类清单。"""
    categories = []
    items = []
    seen = set()

    for block in BLOCKS:
        base, link_col = block["base"], block["link_col"]
        cat = {"name": block["category"], "groups": [], "count": 0}
        current_group = None

        for r in range(FIRST_DATA_ROW, sheet.row_count):
            name = sheet.value(r, base).strip()
            model = sheet.value(r, base + 1).strip()
            resolution = sheet.value(r, base + 2).strip()
            url = sheet.link(r, link_col).strip()

            if not name:
                continue
            # 整行横幅（横向合并 cs>=2）或「名称 == 使用模型」-> 该块内的小标题（子分类）
            if sheet.merge_span(r, base) >= 2 or (model and model == name):
                current_group = {"name": name, "items": []}
                cat["groups"].append(current_group)
                continue
            if not model:
                continue

            if not url:
                continue

            drive = detect_drive(url)
            gname = current_group["name"] if current_group else ""
            item_id = make_id(block["category"], gname, name, model, url)
            if item_id in seen:
                continue
            seen.add(item_id)

            resolution = re.sub(r"(?i)^4k$", "4K", resolution) or "未知"

            item = {
                "id": item_id,
                "name": re.sub(r"\s+", " ", name),
                "model": model,
                "resolution": resolution,
                "drive": drive,
                "drive_name": DRIVE_NAMES.get(drive, drive),
                "share_url": url,
                "pwd_id": quark_pwd_id(url) if drive == "quark" else "",
                "category": block["category"],
                "group": gname,
                "row": r,
                "block": base,
            }
            items.append(item)
            if current_group is None:
                current_group = {"name": "", "items": []}
                cat["groups"].append(current_group)
            current_group["items"].append(item_id)
            cat["count"] += 1

        categories.append(cat)

    # 把「每周更新」拆成两个顶层分类：
    #   每周更新      -> 季度档（2026年10月…）
    #   已经完结 合集 -> Type-Moon / 京都动画 / 高达 / 剧场版 等已完结合集
    weekly = next((c for c in categories if c["name"] == "每周更新"), None)
    if weekly:
        season_groups, collection_groups = [], []
        for group in weekly["groups"]:
            if _SEASON_GROUP.search(group["name"] or ""):
                season_groups.append(group)
            else:
                collection_groups.append(group)
        weekly["groups"] = season_groups
        weekly["count"] = sum(len(g["items"]) for g in season_groups)
        # 「已经完结 合集」这个横幅本身没有条目时只作为分类名，不再保留空分组
        collection_groups = [g for g in collection_groups if g["items"]]
        if collection_groups:
            completed = {
                "name": "已经完结 合集",
                "groups": collection_groups,
                "count": sum(len(g["items"]) for g in collection_groups),
            }
            moved = {iid for g in collection_groups for iid in g["items"]}
            for item in items:
                if item["id"] in moved:
                    item["category"] = "已经完结 合集"
            categories.insert(categories.index(weekly) + 1, completed)

    classes, by_id = assign_type_ids(categories, items)

    return {"categories": categories, "classes": classes,
            "items": items, "item_index": by_id}


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9}
def _cn_number(value):
    s = str(value or "").strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, b = s.split("十", 1)
        tens = _CN_NUM.get(a, 1) if a else 1
        ones = _CN_NUM.get(b, 0) if b else 0
        return tens * 10 + ones
    return _CN_NUM.get(s, 0)


def season_no(name):
    return season_of(name)


def merge_key(name):
    """同名判断：保留季数（S2/第二季/裸数字续作可互通），忽略括号备注。"""
    return normalize_name(season_base(name)) + "|s" + str(season_of(name))


def _year_month(text):
    s = to_simplified(str(text or ""))
    m = re.search(r"(\d{4})\s*年\s*([0-9]{1,2}|[一二两三四五六七八九十]{1,3})\s*月", s)
    if not m:
        return None
    return int(m.group(1)), _cn_number(m.group(2))


def _clean_group(text):
    s = re.sub(r"[（(][^）)]*[）)]", " ", str(text or ""))
    return re.sub(r"\s+", " ", s).strip()


def _find_group(cat, name):
    for g in cat.get("groups", []):
        if (g.get("name") or "") == (name or ""):
            return g
    return None


def _target_group(entry, categories):
    """把第二文档的原始分类/分组映射到主文档的分类和分组名。"""
    kind = entry.get("source_kind") or ""
    raw_group = entry.get("source_group") or ""
    if kind == "tv":
        return "TV动画合集", ""
    if kind == "season":
        weekly = next((c for c in categories if c["name"] == "每周更新"), None)
        ym = _year_month(raw_group)
        if weekly and ym:
            for g in weekly.get("groups", []):
                if _year_month(g.get("name") or "") == ym:
                    return "每周更新", g.get("name") or ""
        return "每周更新", _clean_group(raw_group)
    if kind == "collection":
        # RealCUGAN PRO 只是模型；仍归入 TV动画合集，不作为合集分组
        if "REALCUGAN" in to_simplified(raw_group).upper():
            return "TV动画合集", ""
        cat = next((c for c in categories if c["name"] == "已经完结 合集"), None)
        if cat:
            low = to_simplified(raw_group).lower()
            aliases = []
            if "京阿尼" in low or "京都" in low:
                aliases = ["京都", "京阿尼"]
            elif "型月" in low or "type-moon" in low:
                aliases = ["type-moon", "型月"]
            elif "动画电影" in low or "剧场版" in low:
                aliases = ["剧场版"]
            elif "光之美少女" in low:
                aliases = ["光之美少女"]
            if aliases:
                for g in cat.get("groups", []):
                    n = to_simplified(g.get("name") or "").lower()
                    if any(a in n for a in aliases):
                        return "已经完结 合集", g.get("name") or ""
        return "已经完结 合集", _clean_group(raw_group)
    # 兜底
    return entry.get("source_category") or "已经完结 合集", raw_group


def _source_record(entry):
    return {
        "name": entry.get("name") or "",
        "raw_name": entry.get("raw_name") or entry.get("name") or "",
        "match_aliases": entry.get("match_aliases") or "",
        "resolution": entry.get("resolution") or "",
        "model": entry.get("model") or "",
        "share_url": entry.get("share_url") or "",
        "pwd_id": entry.get("pwd_id") or "",
        "drive": entry.get("drive") or "other",
        "drive_name": entry.get("drive_name") or "其他",
        "source_kind": entry.get("source_kind") or "",
        "source_category": entry.get("source_category") or "",
        "source_group": entry.get("source_group") or "",
        "row": entry.get("row"),
    }


def _already_has_source(item, entry):
    pwd = entry.get("pwd_id") or ""
    url = entry.get("share_url") or ""
    recs = [item] + list(item.get("sources") or [])
    for rec in recs:
        if pwd and rec.get("pwd_id") == pwd:
            return True
        if not pwd and url and (rec.get("share_url") or "") == url:
            return True
    return False


def merge_doc2(parsed, entries, log=print):
    """把第二文档条目并入主文档结构；重复番剧只保留一条并追加 sources。"""
    categories = parsed["categories"]
    items = parsed["items"]
    cats = {c["name"]: c for c in categories}
    by_key = {}
    for item in items:
        by_key.setdefault(merge_key(item.get("name") or ""), []).append(item)

    added = duplicated = skipped = 0
    for entry in entries:
        target_cat_name, target_group_name = _target_group(entry, categories)
        cat = cats.get(target_cat_name)
        if not cat:
            skipped += 1
            continue
        # 先建立/定位目标分组
        group = _find_group(cat, target_group_name)
        key = merge_key(entry.get("raw_name") or entry.get("name") or "")

        cands = by_key.get(key) or []
        best = None
        best_score = -1
        for cand in cands:
            score = 0
            if (cand.get("category") or "") == target_cat_name:
                score += 10
            if (cand.get("group") or "") == (target_group_name or ""):
                score += 4
            if score > best_score:
                best, best_score = cand, score
        if best is not None:
            if not _already_has_source(best, entry):
                src = _source_record(entry)
                src["owner_name"] = best.get("name") or ""
                best.setdefault("sources", []).append(src)
                duplicated += 1
            else:
                skipped += 1
            continue

        if group is None:
            group = {"name": target_group_name, "items": []}
            cat.setdefault("groups", []).append(group)
        item_id = make_id(target_cat_name, target_group_name,
                          entry.get("name") or "", entry.get("model") or "",
                          entry.get("share_url") or "")
        # 极小概率撞 ID，加行号兜底
        existing_ids = {x.get("id") for x in items}
        if item_id in existing_ids:
            item_id = make_id(item_id, entry.get("row") or "")
        item = {
            "id": item_id,
            "name": entry.get("name") or "",
            "model": entry.get("model") or "",
            "resolution": entry.get("resolution") or "未知",
            "drive": entry.get("drive") or "other",
            "drive_name": entry.get("drive_name") or "其他",
            "share_url": entry.get("share_url") or "",
            "pwd_id": entry.get("pwd_id") or "",
            "category": target_cat_name,
            "group": target_group_name,
            "row": entry.get("row") or -1,
            "block": -1,
            "doc2_source": True,
            "match_aliases": entry.get("match_aliases") or "",
        }
        items.append(item)
        group.setdefault("items", []).append(item_id)
        by_key.setdefault(key, []).append(item)
        added += 1

    # 重新计算分类数量、type_id/classes，以及所有来源的 share_count
    for cat in categories:
        cat["count"] = sum(len(g.get("items") or []) for g in cat.get("groups") or [])
    classes, by_id = assign_type_ids(categories, items)
    parsed["classes"] = classes
    parsed["item_index"] = by_id
    assign_share_counts(parsed)
    log("[doc2] 新增 %d 条 ｜ 重复合并 %d 条 ｜ 跳过 %d 条"
        % (added, duplicated, skipped))
    return parsed


def parse_updates(sheet):
    """读取表格顶部的昨日/今日更新说明；B 站 up 主来源在网页静态固定。"""
    lines = []
    seen_lines = set()
    # 更新信息位于表头之上；多扫两行，避免表头位置微调时漏掉
    limit = min(sheet.row_count, FIRST_DATA_ROW + 2)
    for r in range(limit):
        for c in range(sheet.col_count):
            val = sheet.value(r, c).strip()
            if not val:
                continue
            m = re.match(r"^(昨日更新|今日更新)\s*[:：]\s*(.*)$", val)
            if m:
                if val in seen_lines:
                    continue
                seen_lines.add(val)
                label, text = m.group(1), m.group(2)
                text = re.sub(r"\s+", " ", text).strip().rstrip("，,、；; ")
                if text:
                    lines.append({"label": label, "text": text})
                continue
    return {"lines": lines}


def sync(api=None):
    api = api or TABLE_API
    print("[sync] 拉取表格 " + api)
    raw = http_get(api)
    doc = json.loads(raw.decode("utf-8"))
    sheets = doc.get("sheets") or []
    if not sheets:
        raise RuntimeError("表格数据为空")

    sheet = Sheet(sheets[0])
    parsed = parse_sheet(sheet)
    updates = parse_updates(sheet)

    # 第二份 4K 动漫文档（金山文档公开只读分享）。抓取失败时回退缓存，
    # 避免一次网络抖动把已经合并好的第二来源清空。
    entries = []
    try:
        got = doc2.fetch_entries()
        entries = got.get("entries") or []
        print("[doc2] 拉取 %d 条（跳过 %d 条无分享链接）"
              % (len(entries), len(got.get("skipped") or [])))
        try:
            doc2.save_cache(got)
        except OSError as exc:
            print("[doc2] 写缓存失败（不影响本次合并）：%s" % exc)
    except Exception as exc:  # noqa: BLE001
        entries = doc2.load_cache()
        print("[doc2] 拉取失败，使用缓存 %d 条：%s" % (len(entries), exc))
    if entries:
        merge_doc2(parsed, entries)

    items = parsed["items"]
    stat = {}
    for it in items:
        stat[it["drive_name"]] = stat.get(it["drive_name"], 0) + 1

    return {
        "name": doc.get("name") or "4K动漫",
        "table_id": doc.get("id") or TABLE_ID,
        "table_api": api,
        "table_updated_at": doc.get("updatedAt"),
        "synced_at": int(time.time() * 1000),
        "total": len(items),
        "stat": stat,
        "updates": updates,
        "classes": parsed["classes"],
        "categories": parsed["categories"],
        "items": items,
    }


def main():
    try:
        result = sync()
    except Exception as exc:
        print("[sync] 失败: %s" % exc, file=sys.stderr)
        return 1

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)

    print("[sync] 条目 %d 条 -> %s" % (result["total"], OUT_FILE))
    print("[sync] 分类 %d 个顶层 / %d 个类别"
          % (len(result["categories"]), len(result["classes"])))
    for cat in result["categories"]:
        print("       - %s: %d 条, %d 个子分类"
              % (cat["name"], cat["count"], len(cat["groups"])))
    print("[sync] 网盘分布: %s" % result["stat"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
