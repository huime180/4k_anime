#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补全 Bangumi 动漫类型（写进 data/meta.json 的 genres / bgm_tags）

只抓缺类型的条目；每个 Bangumi id 只请求一次，多个番名共用同一 id 会一起写。
抓取失败（网络抖动）的条目留空，下一次同步会自动重试。

    python3 src/fetch_genres.py --jobs 4
    python3 src/fetch_genres.py --all
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading

from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enrich  # noqa: E402
from genres import extract_genres, tag_names  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META_FILE = os.path.join(ROOT, "data", "meta.json")


def _load():
    if not os.path.exists(META_FILE):
        return {}
    with open(META_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def _save(meta):
    tmp = META_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, META_FILE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--all", action="store_true", help="全部重抓（默认只补缺少类型的）")
    args = ap.parse_args()

    meta = _load()
    by_id = {}
    for key, entry in meta.items():
        if not isinstance(entry, dict):
            continue
        bid = entry.get("bgm_id")
        if not bid:
            continue
        if not args.all and "genres" in entry and "bgm_tags" in entry:
            continue
        by_id.setdefault(bid, []).append(key)

    print("[genres] 待补类型 %d 个 Bangumi 条目 / %d 个番名"
          % (len(by_id), sum(len(v) for v in by_id.values())))

    lock = threading.Lock()
    done = 0

    def work(bid):
        nonlocal done
        detail = enrich._subject_detail(bid)
        if not isinstance(detail, dict) or not detail:
            return
        tags = detail.get("tags") or []
        genres = extract_genres(tags)
        raw = tag_names(tags, 20)
        with lock:
            for key in by_id[bid]:
                entry = meta.get(key)
                if entry is not None:
                    entry["genres"] = genres
                    entry["bgm_tags"] = raw
            done += 1
            if done % 50 == 0:
                print("[genres] 已补 %d / %d" % (done, len(by_id)))
                _save(meta)

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        list(pool.map(work, list(by_id.keys())))

    _save(meta)
    filled = sum(1 for v in meta.values() if isinstance(v, dict) and v.get("genres"))
    print("[genres] 完成；有类型 %d / %d" % (filled, len(meta)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
