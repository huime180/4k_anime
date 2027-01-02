#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
4k_anime · 把合集里的条目改指到「二级目录」
==========================================
「每周更新」是**一季一个大文件夹**：一个夸克分享里装着几十部番
（10 个分享装了 216 条条目）。表格里每一行的链接都指向**整个分享**，
所以点开哪一部看到的都是整季的剧集。

这一步在同步之后跑一次，**只做一件事**：匿名列一次目录（申请分享令牌 + 列目录
都不需要登录），把每个条目对应的**二级目录**（分享根 -> 季度合集 -> **番剧目录**）
拼进链接：

    https://pan.quark.cn/s/<pwd>#/list/share/<二级目录的 fid>

再往下（三级目录 = 同一部的分季/分 Part）就**不再细分**了：同一系列放一起看就行。

注意：站点里只有数据，取流/转存/登录全部由 jar 里饭太硬那套负责。

用法:
    python3 src/subfolder.py            # 只处理还没改过的（默认只列到二级目录，很快）
    python3 src/subfolder.py --all      # 全部重算
    python3 src/subfolder.py --deep     # 额外递归番剧目录（很慢，仅在需要按三级目录兜底时用）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
PUBLIC_DIR = os.path.join(ROOT, "public")
TREE_DIR = os.path.join(PUBLIC_DIR, "tree")     # 目录树（静态数据）
# 说明：剧集**不再预列任何清单** —— spider 会自己从「二级目录」开始实时列目录
# （匿名：令牌 + 列目录都不需要登录），只列你点开的那一层，不碰整包、不会 OOM。
# 这里只做两件事：
#   1) 匿名列一次目录名，把每个条目对到它自己包里的**二级目录**（写进 anime.json）
#   2) 结果缓存到 public/tree/<pwd>.json（目录名 + file_num + synced_at，7 天）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from names import meta_key, normalize_name  # noqa: E402
from source_utils import assign_share_counts, iter_records, trim_failed_source_duplicates  # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "quark-cloud-drive/3.14.2 Chrome/112.0.5615.165 Electron/24.4.1 Safari/537.36")
TOKEN_API = "https://drive-h.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL_API = "https://drive-h.quark.cn/1/clouddrive/share/sharepage/detail"
SHARE_URL = "https://pan.quark.cn/s/%s#/list/share/%s"

_TRIM = re.compile(r"(?i)(合集|全系列|番剧合集|剧场版|总集篇|全\s*[0-9一二三四五六七八九十两]+\s*季)")
_TRAD2SIMP = str.maketrans({
    "長": "长", "黃": "黄", "銀": "银", "戰": "战", "雙": "双", "術": "术", "劍": "剑",
    "馬": "马", "鳥": "鸟", "島": "岛", "強": "强", "飛": "飞", "會": "会", "體": "体",
    "樂": "乐", "樣": "样", "魚": "鱼", "點": "点", "蟲": "虫", "夢": "梦", "覺": "觉",
    "讓": "让", "麗": "丽", "灣": "湾", "萬": "万", "與": "与", "為": "为", "亂": "乱",
    "爭": "争", "於": "于", "這": "这", "來": "来", "們": "们", "個": "个", "時": "时",
    "間": "间", "關": "关", "開": "开", "問": "问", "過": "过", "還": "还", "進": "进",
    "遠": "远", "運": "运", "達": "达", "邊": "边", "適": "适", "選": "选", "錢": "钱",
    "鐵": "铁", "錄": "录", "鐘": "钟", "陽": "阳", "陰": "阴", "難": "难", "雲": "云",
    "電": "电", "靜": "静", "項": "项", "順": "顺", "願": "愿", "類": "类", "風": "风",
    "飯": "饭", "驗": "验", "髮": "发", "鬥": "斗", "魯": "鲁", "鮮": "鲜", "鳴": "鸣",
    "鴻": "鸿", "齊": "齐", "齒": "齿", "龜": "龟", "龍": "龙", "宮": "宫", "國": "国",
    "學": "学", "對": "对", "將": "将", "師": "师", "帶": "带", "歸": "归", "氣": "气",
    "聲": "声", "書": "书", "葉": "叶", "語": "语", "說": "说", "讀": "读", "誰": "谁",
    "軍": "军", "農": "农", "輕": "轻", "轉": "转", "車": "车", "連": "连", "週": "周",
    "鋼": "钢", "鏡": "镜", "閉": "闭", "誰": "谁", "驗": "验",
})
_SEASON = re.compile(r"(?i)(?<![a-z0-9])(s\d{1,2}|season\s*\d{1,2})(?![0-9])"
                     r"|第\s*[0-9一二三四五六七八九十]{1,3}\s*[期季部]")
_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_SEASON_NUM = re.compile(r"第\s*([0-9一二三四五六七八九十]+)\s*[期季部]"
                         r"|(?<![a-z])(?:s|season)\s*([0-9]{1,2})(?![0-9])", re.I)


def _json(url, body=None, timeout=25, retries=3):
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={"User-Agent": UA, "Accept": "application/json",
                     "Content-Type": "application/json"} if body is not None
            else {"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.8 * (attempt + 1))
    raise last if last else RuntimeError("请求失败: " + url)


def listdir(pwd_id, stoken, pdir_fid="0"):
    """列目录（每页最多 50 条，要翻页）"""
    out = []
    for page in range(1, 21):
        q = urllib.parse.urlencode({
            "pr": "ucpro", "fr": "pc", "pwd_id": pwd_id, "stoken": stoken,
            "pdir_fid": pdir_fid, "force": "0", "_page": page, "_size": 50,
            "__dt": 1, "__t": int(time.time() * 1000)})
        got = ((_json(DETAIL_API + "?" + q) or {}).get("data") or {}).get("list") or []
        out.extend(got)
        if len(got) < 50:
            break
    return out


# 这层有视频/压缩包 -> 是正片目录；一个都没有 -> 是合集，继续往里
MEDIA_EXT = (".mp4", ".mkv", ".avi", ".ts", ".m2ts", ".rmvb", ".flv", ".wmv", ".mov",
             ".iso", ".mpg", ".mpeg", ".webm", ".zip", ".rar", ".7z", ".tar", ".gz")


def _is_media(name):
    return str(name or "").lower().endswith(MEDIA_EXT)


def collect_share(pwd_id, stoken, max_depth=8):
    """一次遍历同时收：目录树 + 每个目录里的正片

    返回 (dirs, files)：
      dirs  = {fid: {"n": 名字, "p": 上级 fid}}
      files = [{"fid","n","s","tk","p","t","c","d"}]  —— 就是夸克列目录给的
              fid / 文件名 / 大小 / share_fid_token / pdir_fid，外加所在目录名 d
    （共享链接下不需要登录：令牌 + 列目录都是匿名的）
    """
    dirs = {"0": {"n": "分享根目录", "p": ""}}
    files = []

    def walk(fid, depth, dir_name):
        if depth > max_depth:
            return
        try:
            entries = listdir(pwd_id, stoken, fid)
        except Exception:  # noqa: BLE001
            return
        dirs_here = [e for e in entries if e.get("dir")]
        if not (depth > 1 and any(_is_media(e.get("file_name")) for e in entries)):
            for entry in dirs_here:            # 没有正片 -> 这层是合集，继续往里
                child = entry.get("fid") or ""
                name = entry.get("file_name") or ""
                dirs[child] = {"n": name, "p": fid}
                walk(child, depth + 1, name)
        for entry in entries:
            if entry.get("dir") or not _is_media(entry.get("file_name")):
                continue
            files.append({"fid": entry.get("fid") or "", "n": entry.get("file_name") or "",
                          "s": entry.get("size") or 0, "tk": entry.get("share_fid_token") or "",
                          "p": entry.get("pdir_fid") or fid, "t": entry.get("format_type") or "",
                          "c": entry.get("created_at") or 0, "d": dir_name})

    walk("0", 1, "")
    return dirs, files


def collect_share_shallow(pwd_id, stoken):
    """只收二级目录：分享根 -> 下一层（季度合集 -> 番剧目录）。

    这一步以前会逐个番剧目录列文件来判断是否含正片，一个季度分享要发几十次
    请求；但 spider 本来就只从二级目录开始实时列目录，这里其实只需要目录名。
    默认改成只列两层，把每周的同步从数分钟降到几秒；确实需要按三级目录兜底时
    再用 --deep 走完整递归。
    """
    dirs = {"0": {"n": "分享根目录", "p": ""}}
    roots = [e for e in listdir(pwd_id, stoken, "0") if e.get("dir")]
    for entry in roots:
        fid = entry.get("fid") or ""
        if fid:
            dirs[fid] = {"n": entry.get("file_name") or "", "p": "0"}
    if len(roots) == 1:
        # 只有一个根目录时，它通常是「季度合集」包装层，再列一层就是番剧目录
        fid = roots[0].get("fid") or ""
        for entry in listdir(pwd_id, stoken, fid):
            if not entry.get("dir"):
                continue
            cid = entry.get("fid") or ""
            if cid:
                dirs[cid] = {"n": entry.get("file_name") or "", "p": fid}
    return dirs


def second_level(pwd_id):
    """分享里的**二级目录**：分享根 -> 季度合集 -> 番剧目录（再往里不看）"""
    stoken = ((_json(TOKEN_API, {"pwd_id": pwd_id, "passcode": ""}) or {}).get("data") or {}).get("stoken") or ""
    roots = [e for e in listdir(pwd_id, stoken) if e.get("dir")]
    if len(roots) != 1:
        return roots and [(e.get("fid"), e.get("file_name") or "") for e in roots] or []
    kids = [e for e in listdir(pwd_id, stoken, roots[0].get("fid")) if e.get("dir")]
    return [(e.get("fid"), e.get("file_name") or "") for e in kids]


def _norm(text):
    """归一化：**去掉括号（含里面的内容）、所有数字、所有符号**，只留文字

    按你说的「去掉双方的符号、数字、括号内的内容再去匹配」，这样
    「黄泉使者（NASW）」「名侦探 光之美少女（1月番剧）」「JOJO的奇妙冒险 Part6 石之海」
    这些差异都不影响比对。
    """
    s = str(text or "")
    # 第二份文档的分享目录统一带「A 4k / B 4k / N 4k」前缀；第一份文档没有。
    # 不先剥掉它，长标题（如「朝花夕誓-于…」）会包含不了带前缀的短目录名。
    s = re.sub(r"^\s*[A-Za-z]\s*[24][kK]\s*", "", s)
    s = re.sub(r"[\[\(（【][^\]\)）】]*[\]\)）】]", "", s)          # 括号和里面的内容
    s = _TRIM.sub("", s)                                              # 合集/全系列/剧场版…这些尾巴
    s = re.sub(r"第\s*[0-9一二三四五六七八九十]*\s*[期季部]", "", s)        # 第2期 / 第二季 / 第期
    s = re.sub(r"\d+", "", s)                                        # 数字
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", "", s)  # 符号/空格
    s = s.translate(_TRAD2SIMP).lower()
    s = re.sub(r"(?i)(part|season|s)$", "", s)                        # 尾巴上的 Part / S / Season
    return s


def _season(text):
    m = _SEASON_NUM.search(str(text or ""))
    if not m:
        return 0
    raw = m.group(1) or m.group(2) or ""
    return int(raw) if raw.isdigit() else _CN_NUM.get(raw, 0)


def _score(variants, folder, want_season=0):
    """只做「去符号/数字/括号后」的严格比对：完全一样 = 3，互相包含 = 2，否则 0

    （之前那套相似度/共享词/编辑距离问题太多，按你说的简化掉）
    """
    hay = _norm(folder)
    if not hay:
        return 0.0
    best = 0.0
    for v in variants:
        if not v:
            continue
        if v == hay:
            return 3.0
        if len(v) >= 2 and v in hay:
            best = max(best, 2.0)
        elif len(hay) >= 2 and hay in v:
            best = max(best, 1.8)
    return best


def _variants(item, entry):
    """表格名 + Bangumi 别名（目录常写成英文/日文原名）"""
    out = []
    aliases = (entry or {}).get("aliases") or ""
    for raw in [item.get("name") or "", aliases, item.get("vod_alias") or "",
                item.get("match_aliases") or ""]:
        for piece in re.split(r"[、/／|\\]", raw):
            piece = piece.strip()
            for cand in (piece, _TRIM.sub("", piece)):
                n = _norm(cand)
                if len(n) >= 2 and n not in out:
                    out.append(n)
    return out


def pick(item, entry, folders):
    """在二级目录里挑本条目对应的那个（挑不到返回空）"""
    variants = _variants(item, entry)
    want = _season(item.get("name"))
    best, best_score = "", 0.0
    for fid, name in folders:
        score = _score(variants, name, want)
        if score > best_score:
            best, best_score = (fid, name), score
    if best_score >= 0.6:
        return best
    # 兜底：只差一两个字（表格写「章鱼哔」、目录写「章鱼噼」）
    import difflib
    best, best_score = ("", ""), 0.0
    for fid, name in folders:
        hay = _norm(name)
        if not hay:
            continue
        for v in variants:
            if len(v) < 4 or abs(len(hay) - len(v)) > 3:
                continue
            ratio = difflib.SequenceMatcher(None, v, hay).ratio()
            if ratio > best_score:
                best, best_score = (fid, name), ratio
    return best if best_score >= 0.85 else ("", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="全部重算（默认只处理没改过的）")
    ap.add_argument("--deep", action="store_true",
                    help="递归番剧目录，收集三级目录（很慢；需要按三级目录兜底时用）")
    args = ap.parse_args()

    anime_path = os.path.join(DATA_DIR, "anime.json")
    with open(anime_path, encoding="utf-8") as fh:
        anime = json.load(fh)
    meta_path = os.path.join(DATA_DIR, "meta.json")
    meta = {}
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)

    # primary 和额外 sources 都算；同一分享可能被两个文档共同使用
    assign_share_counts(anime)
    records = list(iter_records(anime))
    groups = {}
    for rec in records:
        pwd = rec.get("pwd_id") or ""
        try:
            count = int(rec.get("share_count") or 1)
        except (TypeError, ValueError):
            count = 1
        if pwd and count > 1:
            groups.setdefault(pwd, []).append(rec)

    # 人工核对过的映射（自动匹配认不出来的那些）：优先用，脚本不再猜
    ov_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subfolder_overrides.json")
    overrides = {}
    if os.path.exists(ov_path):
        try:
            with open(ov_path, encoding="utf-8") as fh:
                overrides = {k: v for k, v in json.load(fh).items() if not k.startswith("_")}
        except ValueError:
            overrides = {}
    print("[subfolder] 人工映射 %d 条" % len(overrides))

    print("[subfolder] 合集分享 %d 个，共 %d 条条目"
          % (len(groups), sum(len(v) for v in groups.values())))

    # ---------- 1) 先把每个合集的**目录名**收下来（不再收剧集清单） ----------
    os.makedirs(TREE_DIR, exist_ok=True)
    data, failed = {}, 0
    skipped = 0
    for pwd, items in groups.items():
        man_path = os.path.join(TREE_DIR, pwd + ".json")
        # 缓存键用**分享自己的 file_num**（一次令牌请求就拿到，很快）：
        # 不用「条目名指纹」—— 条目会被我们改指到别的包，指纹一变就永远缓存不中。
        # 分享里加了新剧集 -> file_num 变 -> 重新列目录；没变就直接用上次的清单。
        try:
            tk0 = (_json(TOKEN_API, {"pwd_id": pwd, "passcode": ""}) or {}).get("data") or {}
        except Exception as exc:  # noqa: BLE001
            failed += len(items)
            print("  ! %s 令牌失败：%s（保留原值）" % (pwd, exc))
            continue
        if not args.all and os.path.exists(man_path):
            try:
                man = json.load(open(man_path, encoding="utf-8"))
                # 用清单里记的 synced_at 算新鲜度（CI 是全新 checkout，文件 mtime 都当"刚改"，
                # 用它判断的话清单永远不刷新）
                try:
                    age = time.time() - time.mktime(time.strptime(man.get("synced_at", ""),
                                                                  "%Y-%m-%d %H:%M:%S"))
                except Exception:  # noqa: BLE001
                    age = 9e9
                fresh = age < 7 * 86400
                if (man.get("dirs") and fresh
                        and int(man.get("file_num") or -1) == int(tk0.get("file_num") or -2)):
                    data[pwd] = man
                    skipped += 1
                    continue
            except Exception:  # noqa: BLE001
                pass
        try:
            tk = (_json(TOKEN_API, {"pwd_id": pwd, "passcode": ""}) or {}).get("data") or {}
            stoken = tk.get("stoken") or ""
            if args.deep:
                dirs_all, _files = collect_share(pwd, stoken)
            else:
                dirs_all = collect_share_shallow(pwd, stoken)
            tops = [f for f, v in dirs_all.items() if v.get("p") == "0" and f != "0"]
            if len(tops) == 1:                       # 拍平「季度合集」那层
                wrapper = tops[0]
                for info in dirs_all.values():
                    if info.get("p") == wrapper:
                        info["p"] = "0"
                dirs_all.pop(wrapper, None)
            dirs_all.setdefault("0", {"n": "分享根目录", "p": ""})
            man = {"pwd": pwd, "stoken": stoken, "title": tk.get("title") or "",
                   "synced_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "file_num": tk.get("file_num"), "dirs": dirs_all}
            with open(os.path.join(TREE_DIR, pwd + ".json"), "w", encoding="utf-8") as fh:
                json.dump(man, fh, ensure_ascii=False)
            data[pwd] = man
        except Exception as exc:  # noqa: BLE001
            failed += len(items)
            print("  ! %s 列目录失败：%s（保留原链接）" % (pwd, exc))
        time.sleep(0.2)
    if skipped:
        print("  （%d 个合集的条目没变，直接用了上次的清单，没重新列目录）" % skipped)

    # 每个分享的二级目录（含上级是根的那些）
    level2 = {}
    for pwd, man in data.items():
        level2[pwd] = [(f, v["n"]) for f, v in man["dirs"].items()
                       if v.get("p") == "0" and f != "0"]

    # ---------- 2) 匹配：本包精确 -> 本包近似（所有层级都算候选） ----------
    hit = miss = 0
    for pwd, items in groups.items():
        man = data.get(pwd)
        if not man:
            miss += len(items)
            continue
        # 候选：优先只认**二级目录**（分享根下面那一层）；二级目录都认不出来时，
        # 才往下一层看（有些番藏在「合集」里面，比如 148.银魂合集/3年Z班 银八老师）
        level2 = [(f, v["n"]) for f, v in man["dirs"].items() if v.get("p") == "0" and f != "0"]
        deeper = [(f, v["n"]) for f, v in man["dirs"].items()
                  if v.get("p") not in ("0", "") and f != "0"]
        for item in items:
            manual = overrides.get(item.get("name") or "")
            if manual and manual.get("folder"):
                # 只认本包：目录必须真的在这个条目自己的分享里，否则当没写
                mfid = ""
                for f, v in man["dirs"].items():
                    if v.get("n") == manual["folder"]:
                        mfid = f
                        break
                if mfid:
                    item["subfolder"] = manual["folder"]
                    item["subfolder_fid"] = mfid
                    item["share_url"] = SHARE_URL % (pwd, mfid)
                    item.pop("subfolder_fix", None)
                    item.pop("single_share", None)
                    hit += 1
                    continue
                print("      ! 人工映射不在本包，忽略：%s -> %s" % (item.get("name"), manual["folder"]))
            e = meta.get(meta_key(item.get("name") or "")) or {}
            owner_name = item.get("owner_name") or ""
            if owner_name:
                oe = meta.get(meta_key(owner_name)) or {}
                if oe:
                    e = dict(e)
                    aliases = "、".join(x for x in (e.get("aliases"), oe.get("aliases")) if x)
                    e["aliases"] = aliases
            vs, want = _variants(item, e), _season(item.get("name"))
            best, got = -1.0, None
            for fid, name in level2:
                sc = _score(vs, name, want)
                if sc > best:
                    best, got = sc, (fid, name)
            if best < 1.0:
                for fid, name in deeper:
                    sc = _score(vs, name, want)
                    if sc > best:
                        best, got = sc, (fid, name)
            # 第二份文档的目录名经常和表格译名只差一两个字（寄宿学院/寄宿学园、
            # 领座/邻座、重制/重置…）。第一份文档已有 pick() 的兜底模糊匹配；
            # 这里只对第二份文档来源启用，且必须严格匹配失败后才用，避免误配第一份文档。
            if best < 1.0 and (item.get("doc2_source") or item.get("owner_name")):
                picked = pick(item, e, level2)
                if not picked[0]:
                    picked = pick(item, e, deeper)
                if picked[0]:
                    got = picked
                    best = 1.0
                    print("      · 模糊匹配：%-30s -> %s" % (item["name"][:30], picked[1]))
            if got is not None and best >= 1.0:
                fid, name = got
                item["subfolder"] = name
                if fid:
                    item["subfolder_fid"] = fid
                item["share_url"] = SHARE_URL % (pwd, fid)
                item.pop("subfolder_fix", None)
                hit += 1
            else:
                item["share_url"] = "https://pan.quark.cn/s/" + pwd
                item.pop("subfolder", None)
                item.pop("subfolder_fid", None)
                miss += 1
                print("      · 没认出：%-30s（本包最高 %.2f %s）"
                      % (item["name"][:30], best if best > 0 else 0,
                         (got[1][:26] if got else "-")))
    trimmed = trim_failed_source_duplicates(anime)
    if trimmed:
        print("[subfolder] 清理失效的重复来源 %d 条" % trimmed)

    with open(anime_path, "w", encoding="utf-8") as fh:
        json.dump(anime, fh, ensure_ascii=False)
    print("[subfolder] 定位到二级目录 %d ｜ 没认出 %d ｜ 列目录失败 %d" % (hit, miss, failed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
