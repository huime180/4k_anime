#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多来源条目的公共工具：遍历 primary + 额外 sources，并重算 share_count。"""

from __future__ import annotations


def iter_records(anime):
    """遍历所有可能共用分享的记录：每个条目的 primary 字段 + 额外 sources。"""
    for item in anime.get("items", []):
        yield item
        for src in item.get("sources") or []:
            if isinstance(src, dict):
                yield src


def assign_share_counts(anime):
    """按 pwd_id 统一计算 primary 和额外来源的 share_count。

    同一个夸克分享可能被主文档条目和第二文档来源共同使用，不能只数
    items 里的 primary 字段。
    """
    counts = {}
    for rec in iter_records(anime):
        pwd = rec.get("pwd_id") or ""
        if pwd:
            counts[pwd] = counts.get(pwd, 0) + 1
    for rec in iter_records(anime):
        pwd = rec.get("pwd_id") or ""
        rec["share_count"] = counts[pwd] if pwd else 1


def record_resolved(rec):
    """是否已经拿到可播放的定位；share_count<=1 的不需要二级目录。"""
    if not rec:
        return False
    if not rec.get("pwd_id"):
        return bool(rec.get("share_url"))
    try:
        count = int(rec.get("share_count") or 1)
    except (TypeError, ValueError):
        count = 1
    return count <= 1 or bool(rec.get("subfolder") or rec.get("subfolder_fid"))


def trim_failed_source_duplicates(anime):
    """同一番剧在第二文档里可能出现多条来源；只保留能定位到的来源。

    目录列完后，若 sources 里既有成功定位的来源又有失败来源，删掉失败来源；
    失败来源可能只是第二文档自己的重复/过期链接，保留会把线路数变得更多。
    只有当 sources 里既有好又有坏时才剪，避免主动丢掉详情里唯一的第二来源。
    """
    removed = 0
    for item in anime.get("items", []):
        sources = item.get("sources") or []
        if len(sources) <= 1:
            continue
        good = [s for s in sources if record_resolved(s)]
        bad = [s for s in sources if not record_resolved(s)]
        if good and bad:
            item["sources"] = good
            removed += len(bad)
    if removed:
        assign_share_counts(anime)
    return removed
