#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
4k_anime · 元数据补全（封面 / 简介 / 评分 / 详情）
==================================================
用 Bangumi(番组计划) 搜索接口，按中文番名匹配条目，取封面图、简介、评分、
放送日期，并**补全详情**：年份 / 地区 / 导演 / 演员（声优）。写入 data/meta.json
作为长期缓存，缓存键为归一化后的番名，因此重复运行不会重复请求。

匹配策略（v2）：
  * 用 v0 搜索接口（容错更强），结果自带别名 infobox，别名也参与打分；
  * 从原标题派生多种搜索词：去括号/季数/合集/重制版、括号里的别名、
    「A/B」拆开、空格分段、去掉副标题等；
  * 搜索词不够用再退到「去掉开头 2~3 个字」和 5/6 字滑窗（兜底，不改变打分）；
  * 相似度同时看包含关系、字符二元组覆盖率与编辑距离，短串包含不再误判；
  * 匹配失败（miss）带版本号，算法升级或超过重试间隔后会重新尝试。

    python3 src/enrich.py                 # 只补缺的（增量）
    python3 src/enrich.py --jobs 8        # 并发 8 路
    python3 src/enrich.py --limit 20      # 只跑 20 个（调脚本时用）
    python3 src/enrich.py --all           # 全部重跑（忽略缓存）
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from names import meta_key, name_score, normalize_name, season_base, season_of  # noqa: E402
from genres import extract_genres, tag_names  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
ANIME_FILE = os.path.join(DATA_DIR, "anime.json")
META_FILE = os.path.join(DATA_DIR, "meta.json")
OVERRIDES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "enrich_overrides.json")

BGM_SEARCH = "https://api.bgm.tv/search/subject/%s"
BGM_SEARCH_V0 = "https://api.bgm.tv/v0/search/subjects"
BGM_API = "https://api.bgm.tv/v0"

# 匹配算法版本：升级后旧的 miss 会自动重试一次
MATCH_VERSION = 3
MISS_RETRY_DAYS = 30

# Bangumi 没有统一的「地区」字段：先看 infobox，再看 tags，最后靠放送电视台兜底
REGIONS = ("日本", "中国", "美国", "韩国", "中国香港", "中国台湾", "英国", "法国",
           "德国", "泰国", "印度", "加拿大", "澳大利亚", "意大利", "西班牙", "俄罗斯")
UA = "dsh-4k-anime/1.0 (https://github.com/huime180/4k_anime)"

# 番名里需要剥掉、但不利于搜索的尾巴
_TRIM = re.compile(
    r"(?i)(剧场版|总集篇|合集|全系列|全\s*[0-9一二三四五六七八九十两]+\s*[季期部]|全集|名作之壁|TV动画|"
    r"第\s*[0-9一二三四五六七八九十两]+\s*[期季部]|part\s*\d+|\bs\d{1,2}\b|season\s*\d+|"
    r"\b重制版\b|\bOVA\b|\bOAD\b|\bSP\b|\bBD\b|\b4K\b)"
)
# 搜索词剥离用（和 _TRIM 类似，但不带 \b，避免中文紧贴 S2 时漏掉）
_QUAL = re.compile(
    r"(?i)(全\s*[0-9一二三四五六七八九十两]+\s*[季期部]|合集|全系列|系列|全集|三部曲|"
    r"重制版|重制|名作之壁|总集篇|TV动画)"
)
_SEASON = re.compile(
    r"(?i)(?<![a-z0-9])(?:s\d{1,2}|season\s*\d{1,2})(?![0-9])"
    r"|第\s*[0-9一二三四五六七八九十百两]+\s*[期季部]"
)
_COLLECTION = re.compile(
    r"(?i)(合集|全系列|系列|全集|三部曲|全\s*[0-9一二三四五六七八九十两]+\s*[季期部]|重制版|重制)"
)
_BRACKET = re.compile(r"[\[\(（【][^\]\)）】]*[\]\)）】]")
_BRACKET_NOISE = re.compile(
    r"(?i)(弃坑|重制版|重制|名作之壁|ova|oad|sp|bd|4k|全集|合集|系列|"
    r"全\s*\d+\s*[季期部]|第\s*\d+\s*[季期部])"
)
_NUM_PREFIX = re.compile(r"^\s*\d{1,4}\s*[.\-_、 ]\s*")
_BAD_QUERY = re.compile(
    r"(?i)^(s\d{1,2}|season\s*\d+|第\s*[0-9一二三四五六七八九十两]+\s*[季期部]|"
    r"ova|oad|sp|bd|4k|tv|剧场版|总集篇|重制版|重制|合集|全集|全系列|系列|名作之壁|弃坑)$"
)
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
_PREFER_CURL = [False]      # urllib 一旦被掐断，后面直接走 curl（省一次白等的超时）


def _fetch_json(url, timeout=30, data=None):
    """取 JSON：先 urllib；被掐断就退到系统 curl（有就试）。

    某些网络/设备上 api.bgm.tv 的 HTTPS 响应会被 CDN 中途掐断，但同一台机器
    上 curl 稳定成功；CI 里 urllib 正常，走不到 curl 这一步。
    data 不为 None 时用 POST JSON（Bangumi v0 搜索接口）。
    """
    if not _PREFER_CURL[0]:
        try:
            headers = {"User-Agent": UA, "Accept": "application/json",
                       "Accept-Encoding": "identity"}
            if data is not None:
                headers["Content-Type"] = "application/json"
                req = urllib.request.Request(
                    url, data=json.dumps(data).encode("utf-8"), headers=headers)
            else:
                req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            _PREFER_CURL[0] = True      # 这个网络下 Python 的 HTTPS 栈不可用，别再试

    curl = shutil.which("curl")
    if not curl:
        return None
    try:
        cmd = [curl, "-sS", "--http1.1", "-m", str(timeout),
               "-H", "User-Agent: " + UA, "-H", "Accept: application/json"]
        if data is not None:
            cmd += ["-X", "POST", "-H", "Content-Type: application/json",
                    "--data-binary", json.dumps(data)]
        cmd.append(url)
        out = subprocess.run(cmd, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=timeout + 10)
        if out.returncode == 0 and out.stdout:
            return json.loads(out.stdout.decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        pass
    return None


def bgm_search(keyword, retries=3):
    """返回候选列表；优先 v0（带别名 infobox），空结果/失败时回退旧搜索。"""
    payload = {"keyword": keyword, "filter": {"type": [2]}}
    url = BGM_SEARCH_V0 + "?limit=8"
    for attempt in range(retries):
        got = _fetch_json(url, timeout=25, data=payload)
        if got is not None:
            data = got.get("data") if isinstance(got, dict) else None
            if data:
                return data
            break
        time.sleep(1.5 * (attempt + 2))

    url2 = (BGM_SEARCH % urllib.parse.quote(keyword)) + "?" + urllib.parse.urlencode(
        {"type": 2, "responseGroup": "large", "max_results": 5}
    )
    got = _fetch_json(url2, timeout=25)
    if isinstance(got, dict):
        return got.get("list") or []
    return []


def _subject_detail(bgm_id):
    """取 v0 详情（本地线程内缓存，避免搜索阶段重复请求）"""
    return bgm_get("/subjects/%s" % bgm_id)


def bgm_get(path, retries=4):
    """调 Bangumi v0 接口（429/5xx/连接中断都退避重试）

    不开 gzip：部分网络下分块响应会被中途掐断（IncompleteRead），重试多半能成。
    """
    url = BGM_API + path
    for attempt in range(retries):
        got = _fetch_json(url, timeout=30)
        if got is not None:
            return got
        time.sleep(1.2 * (attempt + 1))
    print("    · v0 接口失败 %s（重试 %d 次）" % (path, retries))
    return {}


# --------------------------------------------------------------------------- #
# 详情字段
# --------------------------------------------------------------------------- #
def infobox_map(detail):
    """把 infobox 拍平成 key -> 字符串"""
    out = {}
    for it in (detail or {}).get("infobox") or []:
        value = it.get("value")
        if isinstance(value, list):
            value = "、".join(str(x.get("v") if isinstance(x, dict) else x) for x in value)
        out[str(it.get("key") or "").strip()] = str(value or "").strip()
    return out


def _add_name(out, value):
    value = str(value or "").strip()
    if value and value not in out:
        out.append(value)


_ALIAS_KEYS = ("别名", "別名", "其他译名", "其它译名", "英文名", "罗马字", "英文")


def _infobox_names(infobox):
    out = []
    for it in infobox or []:
        key = str(it.get("key") or "")
        if not any(x in key for x in _ALIAS_KEYS):
            continue
        value = it.get("value")
        if isinstance(value, list):
            for piece in value:
                if isinstance(piece, dict):
                    _add_name(out, piece.get("v"))
                else:
                    _add_name(out, piece)
        else:
            _add_name(out, value)
    return out


def names_from_subject(detail):
    """一个条目的全部名字：name / name_cn / infobox 别名"""
    out = []
    for key in ("name", "name_cn"):
        _add_name(out, (detail or {}).get(key))
    for name in _infobox_names((detail or {}).get("infobox")):
        _add_name(out, name)
    return out


def pick_area(info, detail):
    for key in ("地区", "国家", "国家/地区", "制作国家"):
        if info.get(key):
            return info[key]
    for tag in (detail or {}).get("tags") or []:
        name = str(tag.get("name") or "")
        if name in REGIONS:
            return name
    if info.get("放送电视台") or info.get("播放电视台") or info.get("其他电视台"):
        return "日本"
    return ""


def pick_director(info, persons_list):
    exact = ("导演", "总导演", "监督", "系列监督", "动画导演", "副导演")
    for rel in exact:
        for p in persons_list or []:
            if str(p.get("relation") or "").strip() == rel:
                return str(p.get("name") or "")
    for p in persons_list or []:
        rel = str(p.get("relation") or "")
        if "导演" in rel or "监督" in rel:
            return str(p.get("name") or "")
    return info.get("导演") or info.get("监督") or ""


def pick_actors(chars, limit=12):
    names = []
    for c in chars or []:
        for a in c.get("actors") or []:
            nm = str(a.get("name") or "").strip()
            if nm and nm not in names:
                names.append(nm)
        if len(names) >= limit:
            break
    return "、".join(names[:limit])


def details_of(bgm_id, detail=None):
    """详情四件套：年份 / 地区 / 导演 / 演员

    details=True 表示**三个接口都拿到了**（不是"问过了"）——
    被 CDN 掐断的那次不算数，下一轮还会重试，否则一次网络抖动就把这部的
    导演/演员永久留空了。
    """
    out = {"year": "", "area": "", "director": "", "actor": "", "aliases": "",
           "genres": "", "bgm_tags": "", "details": False, "no_cast": False}
    if not bgm_id:
        return out
    detail = detail if detail else _subject_detail(bgm_id)
    info = infobox_map(detail)
    persons_list = bgm_get("/subjects/%s/persons" % bgm_id)
    chars = bgm_get("/subjects/%s/characters" % bgm_id)

    names = names_from_subject(detail)
    out["aliases"] = "、".join(names[:12])
    tags = (detail or {}).get("tags") or []
    out["genres"] = extract_genres(tags)
    out["bgm_tags"] = tag_names(tags, 20)

    date = str((detail or {}).get("date") or "") if isinstance(detail, dict) else ""
    out["year"] = date[:4]
    out["area"] = pick_area(info, detail if isinstance(detail, dict) else {})
    out["director"] = pick_director(
        info, persons_list if isinstance(persons_list, list) else [])
    ac = chars if isinstance(chars, list) else []
    out["actor"] = pick_actors(ac)
    out["details"] = bool(detail) and isinstance(persons_list, list) and isinstance(chars, list)
    out["no_cast"] = isinstance(chars, list) and not chars      # 番组确实没有角色/声优
    return out


# --------------------------------------------------------------------------- #
# 搜索词与打分
# --------------------------------------------------------------------------- #
def _push_query(out, value):
    value = re.sub(r"[（(]\s*[)）]", " ", str(value or ""))
    value = re.sub(r"\s+", " ", value).strip(" -_/·、,，。!！?？")
    if len(value) >= 2 and value not in out and not _BAD_QUERY.match(value):
        out.append(value)


def _strip_qual(text):
    s = re.sub(r"[（(][^）)]*[）)]", " ", str(text or ""))
    s = re.sub(r"[【\[][^】\]]*[】\]]", " ", s)
    s = _NUM_PREFIX.sub("", s)
    s = _SEASON.sub(" ", s)
    s = _QUAL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip(" -_/·、,，。!！?？")


def query_variants(title, level=0):
    """由粗到细派生搜索词。

    level 0：标题本身与常见别名（括号内、斜杠拆开、空格分段、副标题）；
    level 1：去掉开头 2~3 个字（「失野同学…」->「同学的普通日常」）；
    level 2：5/6 字滑窗（「不擅长吸血的吸血鬼」->「吸血的吸血鬼」）。
    """
    raw = str(title or "").strip()
    out = []
    _push_query(out, raw)
    _push_query(out, _strip_qual(raw))

    for m in _BRACKET.finditer(raw):
        inner = m.group(0)[1:-1].strip()
        if inner and not _BRACKET_NOISE.search(inner):
            _push_query(out, inner)
    for piece in re.split(r"[/／|｜]", raw):
        if piece.strip():
            _push_query(out, _strip_qual(piece))
    for token in raw.split():
        if len(token) >= 4 and _CJK.search(token):
            _push_query(out, _strip_qual(token))
    for sep in ("~", "～"):
        if sep in raw:
            _push_query(out, _strip_qual(raw.split(sep)[0]))
    if _COLLECTION.search(raw):
        _push_query(out, _strip_qual(raw))

    if level <= 0:
        return out

    plain = _strip_qual(raw)
    extras = []
    if level == 1:
        for drop in (2, 3):
            if len(plain) - drop >= 4:
                _push_query(extras, plain[drop:])
    else:
        for n in (6, 5):
            for i in range(0, max(0, len(plain) - n + 1)):
                _push_query(extras, plain[i:i + n])

    base = set(out)
    return [v for v in extras if v not in base]


def strong_names(title):
    """用于打分的「原标题 + 真别名」；不建议用去掉开头/滑窗得到的搜索词打分。"""
    raw = str(title or "")
    out = []
    _add_name(out, raw)
    for m in _BRACKET.finditer(raw):
        inner = m.group(0)[1:-1].strip()
        if inner and not _BRACKET_NOISE.search(inner):
            _add_name(out, inner)
    for piece in re.split(r"[/／|｜]", raw):
        piece = piece.strip()
        if piece and piece != raw.strip():
            _add_name(out, _strip_qual(piece) or piece)
    return out


def candidate_names(cand):
    """搜索候选的全部可比较名字（含 v0 结果自带的 infobox 别名）"""
    out = []
    for key in ("name_cn", "name"):
        value = cand.get(key) or ""
        if not value:
            continue
        _add_name(out, value)
        for sep in ("～", "~", "——", "—"):
            if sep in value:
                _add_name(out, value.split(sep)[0])
    for name in _infobox_names(cand.get("infobox")):
        _add_name(out, name)
    for name in cand.get("alias") or []:
        _add_name(out, name)
    return out


def _primary_names(cand):
    """候选的正式名（中文名 / 原名），不含 infobox 里的别名"""
    out = []
    for key in ("name_cn", "name"):
        value = cand.get(key) or ""
        if not value:
            continue
        _add_name(out, value)
        for sep in ("～", "~", "——", "—"):
            if sep in value:
                _add_name(out, value.split(sep)[0])
    return out


def _candidate_season(cand):
    """候选正式名里的季数（S2/第二季/裸数字续作）。"""
    n = 1
    for name in _primary_names(cand):
        n = max(n, season_of(name))
    return n


def _score_candidate(cand, strong):
    """返回 (总分, 正式名得分)；同分时优先正式名更像的候选。"""
    primary_names = _primary_names(cand)
    primary = best = 0.0
    for title in strong:
        for name in primary_names:
            score = name_score(title, name)
            if score > primary:
                primary = score
    best = primary
    for name in _infobox_names(cand.get("infobox")) + list(cand.get("alias") or []):
        for title in strong:
            score = name_score(title, name)
            if score > best:
                best = score
    return best, primary


def _collection_score(cand, base):
    """合集标题（灰色三部曲 / 某某合集）允许用去掉合集词后的基名做前缀匹配"""
    if not base or len(base) < 2:
        return 0.0
    for name in candidate_names(cand):
        if normalize_name(name).startswith(base):
            return 0.80
    return 0.0


def _entry_from(cand, match, keyword, detail=None, want_details=True):
    """把候选（搜索结果的 Subject 形状）整理成 meta 里的一条缓存。"""
    images = cand.get("images") or {}
    rating = cand.get("rating") or {}
    images = {k: _reachable(v) for k, v in images.items()}
    extra = details_of(cand.get("id"), detail=detail) if want_details else {}
    return {
        "bgm_id": cand.get("id"),
        "bgm_name": cand.get("name") or "",
        "name_cn": cand.get("name_cn") or "",
        "image": images.get("common") or images.get("medium") or images.get("large") or "",
        "image_large": images.get("large") or "",
        "summary": (cand.get("summary") or "").strip(),
        "score": rating.get("score"),
        "rank": rating.get("rank"),
        "date": cand.get("date") or "",
        "year": extra.get("year") or (cand.get("date") or "")[:4],
        "area": extra.get("area", ""),
        "director": extra.get("director", ""),
        "actor": extra.get("actor", ""),
        "aliases": extra.get("aliases", ""),
        "genres": extra.get("genres") or extract_genres(cand.get("tags") or []),
        "bgm_tags": extra.get("bgm_tags") or tag_names(cand.get("tags") or [], 20),
        "details": bool(extra.get("details")),
        "match": round(match, 3),
        "keyword": keyword,
    }


def resolve_override(title, bgm_id, want_details=True):
    """人工映射：直接按 Bangumi id 取条目；接口失败返回 None 让下一轮重试。"""
    detail = _subject_detail(bgm_id)
    if not isinstance(detail, dict) or not detail:
        return None
    return _entry_from(detail, 1.0, "override", detail=detail, want_details=want_details)


def resolve(title, want_details=True, extra_names=None):
    """返回一条元数据字典；

    返回 None    -> 搜索接口这次**一个候选都没返回**（多半是网络/接口抽风），
                    调用方不要记成「未匹配」，下一轮还会重试；
    返回 False   -> 有候选但名字对不上，才是真·未匹配（记 miss，之后按间隔重试）。
    """
    strong = strong_names(title)
    for extra in extra_names or []:
        _add_name(strong, extra)
    want_season = season_of(title)
    coll_base = normalize_name(_strip_qual(title)) if _COLLECTION.search(title) else ""
    seen, order, keyword_of = {}, [], {}

    def add(cands, keyword):
        for cand in cands or []:
            cid = cand.get("id")
            if not cid or cid in seen:
                continue
            seen[cid] = cand
            order.append(cand)
            keyword_of[cid] = keyword

    def evaluate():
        pool = order
        if want_season > 1:
            matched = [c for c in order if _candidate_season(c) == want_season]
            if matched:
                pool = matched
        best, best_score, best_primary = None, 0.0, 0.0
        for cand in pool:
            score, primary = _score_candidate(cand, strong)
            if coll_base:
                score = max(score, _collection_score(cand, coll_base))
            if score > best_score + 1e-9 or (
                    abs(score - best_score) <= 1e-9 and primary > best_primary):
                best, best_score, best_primary = cand, score, primary
        return best, best_score

    best_cand, best_score = None, 0.0
    for level in (0, 1, 2):
        for keyword in query_variants(title, level):
            add(bgm_search(keyword), keyword)
            best_cand, best_score = evaluate()
            if best_score >= 0.6:
                break
        if best_score >= 0.6:
            break

    if not (best_cand and best_score >= 0.6):
        return False if order else None

    return _entry_from(best_cand, best_score,
                       keyword_of.get(best_cand.get("id"), ""),
                       want_details=want_details)


def _reachable(url):
    """把不可达的图片 CDN 域名换成主站域名，并去掉 v0 的 /r/<尺寸>/ 前缀"""
    if not url:
        return url
    url = (url.replace("http://lain.bgm.tv", "https://bgm.tv")
              .replace("https://lain.bgm.tv", "https://bgm.tv"))
    return re.sub(r"/r/\d+/pic/cover/", "/pic/cover/", url)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _migrate_meta(meta):
    """番名归一化规则升级后，把旧缓存键挪到新键上，避免丢掉已有封面/详情。"""
    out = {}
    changed = False
    for key, value in meta.items():
        # 续作的 meta 键带 |sN；不要再按第一季的 normalize_name 合并掉。
        new_key = key if "|s" in key else (normalize_name(key) or key)
        if new_key != key:
            changed = True
        if new_key not in out:
            out[new_key] = value
            continue
        changed = True
        old = out[new_key]
        if (not old.get("image") and value.get("image")) or (
                not old.get("details") and value.get("details")):
            out[new_key] = value
    # 旧版本可能把 v0 的 /r/400/ 前缀直接写进了缓存，这里顺手归一化
    for value in out.values():
        if not isinstance(value, dict):
            continue
        for field in ("image", "image_large"):
            if value.get(field):
                clean = _reachable(value[field])
                if clean != value[field]:
                    value[field] = clean
                    changed = True
    return out, changed


def main():
    argv = sys.argv[1:]
    limit = None
    if "--limit" in argv:
        limit = int(argv[argv.index("--limit") + 1])
    only_missing = "--all" not in argv

    with open(ANIME_FILE, encoding="utf-8") as fh:
        anime = json.load(fh)

    meta = {}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, encoding="utf-8") as fh:
                meta = json.load(fh)
        except ValueError:
            meta = {}
    meta, migrated = _migrate_meta(meta)
    if migrated:
        print("[enrich] 已迁移旧缓存键")

    overrides = {}
    if os.path.exists(OVERRIDES_FILE):
        try:
            with open(OVERRIDES_FILE, encoding="utf-8") as fh:
                overrides = json.load(fh)
        except ValueError:
            overrides = {}
    overrides = {k: v for k, v in overrides.items() if not str(k).startswith("_")}
    override_by_norm = {normalize_name(k): v for k, v in overrides.items()}
    override_by_key = {meta_key(k): v for k, v in overrides.items()}

    keys = {}
    items_by_key = {}
    for item in anime["items"]:
        key = meta_key(item["name"])
        if not key:
            continue
        keys.setdefault(key, item["name"])
        items_by_key.setdefault(key, item)

    def base_alias_names(title):
        """续作候选名和本季标题差异大时，用第一季的官名/别名帮它对齐。"""
        if season_of(title) <= 1:
            return []
        base = season_base(title)
        if not base:
            return []
        out = []
        base_key = meta_key(base)
        base_meta = meta.get(base_key) or {}
        for field in ("name_cn", "bgm_name"):
            _add_name(out, base_meta.get(field))
        for piece in str(base_meta.get("aliases") or "").split("、"):
            _add_name(out, piece)
        base_item = items_by_key.get(base_key) or {}
        _add_name(out, base_item.get("name"))
        for piece in str(base_item.get("vod_alias") or "").split("、"):
            _add_name(out, piece)
        return out

    now = time.time()

    def miss_done(e):
        if e.get("miss_version") != MATCH_VERSION:
            return False
        try:
            return now - float(e.get("miss_at") or 0) < MISS_RETRY_DAYS * 86400
        except (TypeError, ValueError):
            return False

    def done(k):
        """封面 + 详情都拿过才算补全（details 标记见 details_of）"""
        e = meta.get(k) or {}
        if e.get("miss"):
            return miss_done(e)          # 定期重试；算法升级后也会重试
        if not e.get("image"):
            return False
        if not e.get("bgm_id"):
            return True
        if not e.get("details") or "aliases" not in e:
            return False                       # 别名是后来才加的字段，老缓存要补一次
        # 拿到过详情，但演员是空的、而且这次不是「本来就没有声优」-> 值得再试一次
        return bool(e.get("actor")) or bool(e.get("no_cast"))

    def override_bgm(title):
        override = (overrides.get(title)
                    or override_by_key.get(meta_key(title))
                    or override_by_norm.get(normalize_name(title)))
        return override.get("bgm_id") if isinstance(override, dict) else override

    def override_needs_apply(title, key):
        oid = override_bgm(title)
        if not oid:
            return False
        e = meta.get(key) or {}
        return str(e.get("bgm_id")) != str(oid) or not e.get("image")

    def only_details(k):
        """已经匹配到番组、只差详情（年份/地区/导演/演员）"""
        e = meta.get(k) or {}
        if not e.get("bgm_id") or done(k):
            return False
        oid = override_bgm(keys[k])
        if oid and str(oid) != str(e.get("bgm_id")):
            return False
        return True

    todo = [k for k in keys
            if (not (only_missing and done(k)))
            or override_needs_apply(keys[k], k)]
    if limit:
        todo = todo[:limit]
    print("[enrich] 待补全 %d / 共 %d 个番名" % (len(todo), len(keys)))

    jobs = 1
    if "--jobs" in argv:
        jobs = max(1, int(argv[argv.index("--jobs") + 1]))

    lock = threading.Lock()
    stat = {"hit": 0}

    def handle(idx, key):
        """补一个番名：番组已确定的走快路径（只补详情），否则先搜索再补详情"""
        title = keys[key]
        entry = None
        found = None
        if only_details(key):
            # 快路径：不重新搜索，也不重复下载封面/简介
            entry = dict(meta[key])
            try:
                entry.update(details_of(entry["bgm_id"]))
            except Exception as exc:  # noqa: BLE001
                entry["details"] = False          # 下一轮再试
                with lock:
                    print("  [%d/%d] %s -> 详情异常 %s" % (idx, len(todo), title[:24], exc))
            note = "详情 %s / %s / %s" % (entry.get("year") or "-", entry.get("area") or "-",
                                        (entry.get("director") or "-")[:12])
        else:
            try:
                override_id = override_bgm(title)
                if override_id:
                    found = resolve_override(title, override_id)
                else:
                    found = resolve(title, extra_names=base_alias_names(title))
            except Exception as exc:  # noqa: BLE001
                found = None
                with lock:
                    print("  [%d/%d] %s -> 异常 %s" % (idx, len(todo), title[:24], exc))
            if isinstance(found, dict):
                note = "%s (%.2f)" % ((found["name_cn"] or found["bgm_name"])[:22],
                                      found["match"])
            elif found is False:
                note = "未匹配（有候选但名字对不上）"
            else:
                note = "接口没返回候选，下次再试"

        with lock:
            if entry is not None:
                meta[key] = entry
                stat["hit"] += 1
            elif isinstance(found, dict):
                meta[key] = found
                stat["hit"] += 1
            elif found is False:
                meta[key] = {"bgm_id": None, "image": "", "miss": True,
                             "miss_version": MATCH_VERSION, "miss_at": int(now)}
            # found is None：什么都不写，留给下一轮（别把网络抖动记成「没这部番」）
            print("  [%d/%d] %-28s -> %s" % (idx, len(todo), title[:28], note))
            if stat["hit"] and stat["hit"] % 25 == 0:
                _save(meta)

    if jobs > 1:
        # Bangumi 单个请求只要几百毫秒，慢的是「失败重试 + 串行等待」，
        # 所以这里允许并发抓；每个 workers 各自独立，meta 写入用锁护住。
        print("[enrich] 并发 %d 路" % jobs)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            list(pool.map(lambda kv: handle(*kv), list(enumerate(todo, 1))))
    else:
        for idx, key in enumerate(todo, 1):
            handle(idx, key)
            time.sleep(0.35)

    _save(meta)
    hit = stat["hit"]
    ok = sum(1 for v in meta.values() if v.get("image"))
    print("[enrich] 本轮命中 %d/%d；累计有封面 %d/%d"
          % (hit, len(todo), ok, len(meta)))
    print("[enrich] 匹配算法 v%d；miss 重试间隔 %d 天" % (MATCH_VERSION, MISS_RETRY_DAYS))
    return 0


def _save(meta):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(META_FILE, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    raise SystemExit(main())
