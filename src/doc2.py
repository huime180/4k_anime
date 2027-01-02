#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第二个 4K 动漫文档（金山文档公开只读分享：动画分享 / 森岛遥_t）。

公开下载接口不需要登录：
  GET https://www.kdocs.cn/api/office/file/cddJyg6ErEgr/download
  -> {"download_url": ...} -> 下载 .ksheet（实际是 xlsx 结构）

文档结构（当前版本）：
  * 左侧 A-I 列：TV动画（大量条目共用少量分享链接，0-100 等只是分享批次）
  * 右侧 J-R 列：季度新番（按 YYYY年M月新番 分组），后面接 已经合集
    （京阿尼动画 / 型月世界观 / 光之美少女系列 / 动画电影 / RealCUGAN PRO）
只解析数据，不在这里做分类映射和重复合并。
"""

from __future__ import annotations

import io
import json
import os
import re
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
CACHE_FILE = os.path.join(DATA_DIR, "doc2.json")
DOC2_LINK = os.environ.get("DOC2_LINK", "https://www.kdocs.cn/l/cddJyg6ErEgr")
DOC2_SID = os.environ.get("DOC2_SID", "cddJyg6ErEgr")
DOWNLOAD_API = "https://www.kdocs.cn/api/office/file/%s/download" % DOC2_SID
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

DRIVE_NAMES = {
    "quark": "夸克", "pikpak": "PikPak", "aliyun": "阿里云盘",
    "cloud189": "天翼云盘", "baidu": "百度网盘", "uc": "UC网盘",
    "other": "其他",
}
_SEASON_GROUP = re.compile(r"^\s*\d{4}\s*年.*新番")


def _http_get(url, timeout=40, headers=None, json_body=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if json_body:
        return json.loads(data.decode("utf-8"))
    return data


def fetch_workbook():
    """公开分享下载接口；返回 .ksheet 的 zip 字节。"""
    meta = _http_get(DOWNLOAD_API, timeout=30, headers={
        "Referer": DOC2_LINK, "Accept": "application/json",
    }, json_body=True)
    url = (meta or {}).get("download_url") or ""
    if not url:
        raise RuntimeError("金山文档下载接口没有返回 download_url")
    return _http_get(url, timeout=120)


def _clean_title(raw):
    s = str(raw or "").strip()
    # 括号里都是更新集数/重制/含全系列等状态；去掉后既干净也便于和主文档比对
    stripped = re.sub(r"[（(][^）)]*[）)]", " ", s)
    stripped = re.sub(r"\s+", " ", stripped).strip(" ，,、。")
    return stripped or s


def _match_aliases(raw):
    """括号里的备注也留着做目录匹配（例如“搜Kimetsu no Yaiba”）。"""
    out = []
    for m in re.finditer(r"[（(]([^）)]*)[）)]", str(raw or "")):
        val = m.group(1).strip()
        if val.startswith("搜"):
            val = val[1:].strip()
        if not val:
            continue
        if any(x in val for x in ("更新至", "重制", "含全系列", "含前", "和谐")):
            continue
        if val not in out:
            out.append(val)
    return "、".join(out)


def _norm_res(value):
    s = re.sub(r"\s+", "", str(value or "")).lower()
    if s in ("4k", "2160p", "2160"):
        return "4K"
    if s in ("2k", "1440p", "1440"):
        return "2K"
    if s in ("1080p", "1080"):
        return "1080p"
    return str(value or "").strip() or "未知"


def _drive_of(url):
    try:
        host = (urlparse(str(url or "")).hostname or "").lower()
    except Exception:  # noqa: BLE001
        host = ""
    if "pan.quark.cn" in host or "drive.quark.cn" in host:
        return "quark"
    if "pikpak.com" in host or "mypikpak.com" in host:
        return "pikpak"
    if "aliyundrive.com" in host or "alipan.com" in host:
        return "aliyun"
    if "cloud.189.cn" in host:
        return "cloud189"
    if "pan.baidu.com" in host:
        return "baidu"
    if "drive.uc.cn" in host:
        return "uc"
    return "other"


def _pwd_id(url):
    m = re.search(r"/s/([0-9a-zA-Z]+)", str(url or ""))
    return m.group(1) if m else ""


def _col_num(name):
    n = 0
    for ch in name:
        n = n * 26 + (ord(ch) - 64)
    return n


def _parse_ref(ref):
    ref = str(ref or "").strip()
    if ":" not in ref:
        m = re.match(r"([A-Z]+)(\d+)", ref)
        if not m:
            return None
        c = _col_num(m.group(1))
        r = int(m.group(2))
        return r, r, c, c
    a, b = ref.split(":", 1)
    m1 = re.match(r"([A-Z]+)(\d+)", a)
    m2 = re.match(r"([A-Z]+)(\d+)", b)
    if not m1 or not m2:
        return None
    r1, c1 = int(m1.group(2)), _col_num(m1.group(1))
    r2, c2 = int(m2.group(2)), _col_num(m2.group(1))
    return min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)


def _shared_strings(z):
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    out = []
    for si in root.findall(NS + "si"):
        out.append("".join(t.text or "" for t in si.iter(NS + "t")))
    return out


def _rels(z, path):
    if path not in z.namelist():
        return {}
    root = ET.fromstring(z.read(path))
    return {rel.get("Id"): rel.get("Target") for rel in root.findall(PKG_REL_NS + "Relationship")}


def _sub_bytes(data, start, end):
    i = data.find(start)
    if i < 0:
        return b""
    j = data.find(end, i)
    if j < 0:
        return b""
    return data[i:j + len(end)]


def parse_workbook(data):
    """解析 zip/xlsx 字节，返回来源条目和简单统计。"""
    z = zipfile.ZipFile(io.BytesIO(data))
    ss = _shared_strings(z)
    sheet = z.read("xl/worksheets/sheet1.xml")
    rels = _rels(z, "xl/worksheets/_rels/sheet1.xml.rels")

    cells = {}
    sheet_data = _sub_bytes(sheet, b"<sheetData", b"</sheetData>")
    if not sheet_data:
        raise RuntimeError("第二文档没有 sheetData")
    # 从完整 worksheet 中截出的片段没有默认命名空间，需要补回去
    sheet_data = sheet_data.replace(
        b"<sheetData",
        b'<sheetData xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"',
        1,
    )
    root = ET.fromstring(sheet_data)
    for row in root.findall(".//" + NS + "row"):
        for c in row.findall(NS + "c"):
            ref = c.get("r") or ""
            m = re.match(r"([A-Z]+)(\d+)", ref)
            if not m:
                continue
            r, col = int(m.group(2)), m.group(1)
            typ = c.get("t")
            v = c.find(NS + "v")
            val = ""
            if typ == "s" and v is not None:
                try:
                    val = ss[int(v.text)]
                except (ValueError, IndexError):
                    val = v.text or ""
            elif typ == "inlineStr":
                isel = c.find(NS + "is")
                if isel is not None:
                    val = "".join(t.text or "" for t in isel.iter(NS + "t"))
            elif v is not None:
                val = v.text or ""
            if val != "":
                cells[(r, col)] = val

    max_row = max((r for r, _ in cells), default=0)

    # 分享链接：hyperlinks 中的单个单元格/范围
    links = {}
    hl_block = _sub_bytes(sheet, b"<hyperlinks", b"</hyperlinks>")
    if hl_block:
        # 截出的片段不带根命名空间，r:id 会 unbound；补上前缀声明
        hl_block = hl_block.replace(
            b"<hyperlinks",
            b'<hyperlinks xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"',
            1,
        )
        hroot = ET.fromstring(hl_block)
        for h in hroot.findall(".//" + NS + "hyperlink"):
            ref = h.get("ref") or ""
            rid = h.get(REL_NS + "id") or h.get("id") or ""
            target = rels.get(rid, "")
            if not target:
                continue
            rect = _parse_ref(ref)
            if not rect:
                continue
            r1, r2, c1, c2 = rect
            # 只展开网盘列 I(9) / R(18)，避免无谓膨胀
            for col, col_idx in (("I", 9), ("R", 18)):
                if c1 <= col_idx <= c2:
                    for r in range(r1, min(r2, max_row) + 1):
                        links[(r, col)] = target

    # 仅保留覆盖 I/R 列的合并区域，用于补全合并网盘单元格上的链接
    merge_anchor = {}
    mb = _sub_bytes(sheet, b"<mergeCells", b"</mergeCells>")
    if mb:
        for mm in re.finditer(rb'<mergeCell ref="([^"]*[IR][^"]*)"', mb):
            rect = _parse_ref(mm.group(1).decode("ascii", "ignore"))
            if not rect:
                continue
            r1, r2, c1, c2 = rect
            if r1 > max_row:
                continue
            for col, col_idx in (("I", 9), ("R", 18)):
                if c1 <= col_idx <= c2:
                    for r in range(r1, min(r2, max_row) + 1):
                        merge_anchor[(r, col)] = (r1, col)

    def share_at(r, col):
        url = links.get((r, col))
        if url:
            return url
        anchor = merge_anchor.get((r, col))
        if anchor:
            return links.get(anchor) or ""
        return ""

    entries = []
    skipped = []
    left_group = ""
    right_group = ""
    right_kind = ""
    for r in range(19, max_row + 1):
        a = str(cells.get((r, "A")) or "").strip()
        b = str(cells.get((r, "B")) or "").strip()
        if a and not b:
            left_group = a

        # 右侧：J 是分组/分辨率，K 是番名；分组标题在 K 为空时出现
        j = str(cells.get((r, "J")) or "").strip()
        k = str(cells.get((r, "K")) or "").strip()
        if j and not k and j.lower() not in ("4k", "2k", "1080p"):
            right_group = j
            right_kind = "season" if _SEASON_GROUP.match(j) else "collection"

        if b and b != "资源名称":
            url = share_at(r, "I")
            if not url:
                skipped.append((r, b))
            else:
                entries.append({
                    "name": _clean_title(b),
                    "raw_name": b,
                    "match_aliases": _match_aliases(b),
                    "resolution": _norm_res(a),
                    "model": str(cells.get((r, "G")) or "").strip(),
                    "share_url": url,
                    "pwd_id": _pwd_id(url),
                    "drive": _drive_of(url),
                    "drive_name": DRIVE_NAMES.get(_drive_of(url), "其他"),
                    "source_kind": "tv",
                    "source_category": "TV动画",
                    "source_group": left_group,
                    "row": r,
                })

        if k and k != "资源名称":
            url = share_at(r, "R")
            if not url:
                skipped.append((r, k))
            else:
                group = right_group or ""
                kind = right_kind or ("season" if _SEASON_GROUP.match(group) else "collection")
                model = str(cells.get((r, "P")) or cells.get((r, "O")) or "").strip()
                entries.append({
                    "name": _clean_title(k),
                    "raw_name": k,
                    "match_aliases": _match_aliases(k),
                    "resolution": _norm_res(j),
                    "model": model,
                    "share_url": url,
                    "pwd_id": _pwd_id(url),
                    "drive": _drive_of(url),
                    "drive_name": DRIVE_NAMES.get(_drive_of(url), "其他"),
                    "source_kind": kind,
                    "source_category": "季度新番" if kind == "season" else "已经合集",
                    "source_group": group,
                    "row": r,
                })

    return {
        "link": DOC2_LINK,
        "fetched_at": int(time.time()),
        "entries": entries,
        "skipped": skipped,
    }


def fetch_entries():
    """下载并解析第二文档；失败会抛异常。"""
    return parse_workbook(fetch_workbook())


def load_cache():
    if not os.path.exists(CACHE_FILE):
        return []
    try:
        with open(CACHE_FILE, encoding="utf-8") as fh:
            obj = json.load(fh)
        return obj.get("entries") or []
    except (OSError, ValueError):
        return []


def save_cache(parsed):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as fh:
        json.dump(parsed, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    parsed = fetch_entries()
    print(json.dumps({"entries": len(parsed["entries"]), "skipped": len(parsed["skipped"]),
                      "link": parsed["link"]}, ensure_ascii=False))
