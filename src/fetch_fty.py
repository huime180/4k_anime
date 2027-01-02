#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
4k_anime · 自动解析饭太硬配置并插入 4k_anime 线路
=================================================
饭太硬的 /tv 接口是把配置藏在图片里的（前端看起来就是一张图）：

    前 N 字节 : 一张真 JPEG（FF D8 ... FF D9）
    EOI 之后  : base64 文本 -> 解码即配置 JSON
    该 JSON   : 还带 // 注释，必须用宽松 JSON 解析

本脚本抓它 -> 解码 -> 在「🗂我的云盘┃配置」后面插入 4k_anime -> 输出
config/fty_with_4k_anime.json（唯一一份配置），并复制一份到 public/config/，
供站点直出配置地址；两份都由 GitHub Actions 定时自动更新。

只维护这一种线路写法：type 3 + csp_Anime4KGuard，解析/登录全部转发给 jar 里
饭太硬原生的夸克实现；本项目自己的站点里**不含任何解析**，只放静态 JSON 数据。

用法：
    python3 src/fetch_fty.py                      # 默认官方地址
    python3 src/fetch_fty.py --source mirror      # 用 GitHub 镜像兜底
"""

from __future__ import annotations

import argparse
import copy
import glob
import hashlib
import base64
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "config", "fty_with_4k_anime.json")               # 唯一的配置：csp_Anime4KGuard

# 数据源站点（只放 anime.json/meta.json/cover，不含任何解析）：默认自定义域名。
# 绑定域名后把 Action 变量 DATA_BASE 设为 https://<域名>；data2 用 gh-proxy raw 兜底。
CUSTOM_BASE = "https://anime.huime.top"
DATA_BASE = (os.environ.get("DATA_BASE") or CUSTOM_BASE).rstrip("/")

# 官方配置里的 jar 以前套 gh-proxy；现在我们的合并 jar 直接随站点放在
# public/jar/h/，由自定义域名（或 DATA_BASE）直出。
RAW_BASE = "https://raw.githubusercontent.com/huime180/4k_anime/main"
GH = "https://gh-proxy.com/"
DATA_RAW_RAW = RAW_BASE + "/public/anime.json"
MERGED_JAR = DATA_BASE + "/jar/4k_anime_fty_merged.jar"
UPSTREAM_INFO = os.path.join(ROOT, "data", "upstream.json")   # 上游官方 jar 的地址+md5
JAR_DIR = os.path.join(ROOT, "jar")


def jar_spec(url: str, filename: str) -> str:
    """jar 地址：**文件名里带内容 md5**，再带 `;md5;<md5>`。

    为什么文件名也要带 md5：App 会缓存配置和 jar，两边刷新时间不一样。
    以前文件名固定（…merged.jar），旧配置声明旧 md5、线上 jar 已经换了新的，
    App 校验不过就**拒绝加载 spider**（表现：所有线路没有分类 / 视频线路加载失败）。
    现在每个内容都对应一个**唯一文件名**，旧配置指向旧文件、新配置指向新文件，
    任何缓存组合都能自洽。
    """
    path = os.path.join(JAR_DIR, filename)
    stem, ext = os.path.splitext(os.path.basename(filename))
    base = url.rsplit("/", 1)[0]                       # …/jar
    try:
        with open(path, "rb") as fh:
            md5 = hashlib.md5(fh.read()).hexdigest()
        return "%s/h/%s.%s%s;md5;%s" % (base, stem, md5, ext, md5)
    except OSError:
        pass
    # 本地没构建产物时（比如只在仓库里改配置），退回到 **仓库里最新的那个 jar/h 文件**，
    # 保证生成的地址一定指向真实存在的文件（以前这里会退回不带 md5 的裸地址 → App 404）
    import glob
    cands = sorted(glob.glob(os.path.join(JAR_DIR, "h", "%s.*%s" % (stem, ext))),
                   key=os.path.getmtime, reverse=True)
    if cands:
        name = os.path.basename(cands[0])
        md5 = name[len(stem) + 1: -len(ext)]
        return "%s/h/%s;md5;%s" % (base, name, md5)
    return url


def gh_wrap(url: str) -> str:
    """只对 github 系地址套 gh-proxy。

    gh-proxy 是给 raw.githubusercontent/github 用的：官方 jar 现在挂在
    第三方 CDN（伪装成 .jpg），**套 gh-proxy 会直接拉不到** —— 实测代价就是
    所有 csp_* 线路初始化失败、分类全空。所以非 github 地址必须原样用。
    """
    if not url:
        return url
    if url.startswith(GH):
        return url
    if "raw.githubusercontent.com" in url or "github.com/" in url:
        return GH + url
    return url


def official_jar() -> str:
    """官方 jar 的地址（`spider` 字段用），和官方配置一样形如 `地址;md5;xx`。

    官方 55 条线路全都依赖这个 jar（loader dex + assets/*.so + 加密 guard），
    所以**不替换它**：一条官方线路都不动；我们那条线要用自己的类时，
    写在它自己的 "jar" 字段里（见 build_line）。
    """
    try:
        with open(UPSTREAM_INFO, encoding="utf-8") as fh:
            info = json.load(fh)
        url, md5 = str(info.get("url", "")), str(info.get("md5", ""))
        if url:
            return gh_wrap(url + (";md5;" + md5 if md5 else ""))
    except (OSError, ValueError):
        pass
    return gh_wrap("https://raw.githubusercontent.com/youhunwl/TVBox/master/jar/饭太硬.jar")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# 官方：www.饭太硬.cc/tv （punycode）
OFFICIAL = "http://www.xn--sss604efuw.cc/tv"
# 镜像兜底（同一份配置的明文版）
MIRRORS = [
    "https://raw.githubusercontent.com/youhunwl/TVBox/master/tvbox.json",
    "https://gh-proxy.com/https://raw.githubusercontent.com/youhunwl/TVBox/master/tvbox.json",
]

# 4k_anime 线路的接口地址（服务端）。同机/跨设备都可用局域网 IP。
ANCHOR_KEYS = ("MDrive",)          # 插到这个站点后面


# /tv 对头部敏感：实测带 Referer 才给图；Chrome UA 有时被回网站 HTML。
# 所以按「最像 curl」优先的顺序逐个试，且只接受看起来是伪装配置的响应。
HEADER_SETS = [
    {"User-Agent": "curl/8.0.1", "Accept": "*/*",
     "Referer": "http://www.xn--sss604efuw.cc/"},
    {"User-Agent": UA, "Accept": "*/*",
     "Referer": "http://www.xn--sss604efuw.cc/"},
    {"User-Agent": UA, "Accept": "image/avif,image/webp,*/*",
     "Referer": "http://www.xn--sss604efuw.cc/tv"},
    {"User-Agent": UA, "Accept": "*/*"},
]


def looks_like_disguised(raw: bytes) -> bool:
    """伪装配置的两种形态：JPEG 打头（尾部藏 base64）或直接就是明文 JSON"""
    if not raw:
        return False
    if raw[:2] == b"\xff\xd8":
        return raw.rfind(b"\xff\xd9") > 0
    head = raw.lstrip()[:1]
    return head in (b"{", b"\xef")          # JSON / UTF-8 BOM


LOCAL_PROXY = os.environ.get("HTTP_PROXY_LOCAL", "http://127.0.0.1:7890")


def http_get(url, timeout=40, headers=None, tries=None, use_proxy=False):
    """带重试与多头部组合的 GET；返回首个「像样」的响应。

    饭太硬站点是 Cloudflare，国内直连常被 reset；必要时可走本机代理
    （boxproxy 的 http 入口，默认 127.0.0.1:7890）。
    """
    last = None
    sets = [headers] if headers else (tries or HEADER_SETS)
    openers = []
    if use_proxy:
        openers.append(urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": LOCAL_PROXY, "https": LOCAL_PROXY})))
    openers.append(urllib.request.build_opener())
    for op in openers:
        for hdr in sets:
            for attempt in range(2):
                req = urllib.request.Request(url, headers=hdr)
                try:
                    with op.open(req, timeout=timeout) as resp:
                        raw = resp.read()
                    if looks_like_disguised(raw):
                        return raw
                    last = "响应不像配置(%d 字节, 头 %r)" % (len(raw), raw[:12])
                except Exception as exc:  # noqa: BLE001
                    last = "%s: %s" % (type(exc).__name__, str(exc)[:70])
                time.sleep(0.6)
    raise RuntimeError("拿不到有效响应（最后一次：%s）" % last)


def decode_fanty(raw: bytes) -> dict:
    """饭太硬 /tv：JPEG + 尾部 base64 配置"""
    end = raw.rfind(b"\xff\xd9")
    tail = raw[end + 2:] if end >= 0 else raw
    b64 = re.sub(rb"\s+", b"", tail)
    if len(b64) < 16:
        raise ValueError("响应里没有 base64 配置段")
    dec = base64.b64decode(b64 + b"=" * (-len(b64) % 4))
    return _lenient_json(dec)


def _lenient_json(blob: bytes) -> dict:
    s = blob[blob.find(b"{"):].decode("utf-8", "replace")
    s = re.sub(r"^\s*//.*$", "", s, flags=re.M)        # 去掉整行 // 注释
    s = re.sub(r",(\s*[}\]])", r"\1", s)               # 去掉尾逗号
    return json.loads(s)


def load_base(source: str) -> tuple[dict, str]:
    """返回 (配置, 来源说明)"""
    if source in ("auto", "official"):
        try:
            try:
                raw = http_get(OFFICIAL)
            except Exception:                      # 直连不行就走本机代理
                print("[fty] 官方直连失败，改走 %s" % LOCAL_PROXY)
                raw = http_get(OFFICIAL, use_proxy=True)
            d = decode_fanty(raw)
            if d.get("sites"):
                return d, "official(饭太硬 /tv 解码)"
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
            if source == "official":
                raise
            print("[fty] 官方地址失败(%s)，转镜像兜底" % exc)
    for url in MIRRORS:
        try:
            raw = http_get(url)
            if raw[:2] == b"\xff\xd8":
                return decode_fanty(raw), "mirror(图片解码) " + url
            return _lenient_json(raw), "mirror(明文) " + url
        except Exception as exc:  # noqa: BLE001
            print("[fty] 镜像失败 %s: %s" % (url, exc))
    raise RuntimeError("所有来源都拿不到饭太硬配置")


def build_line() -> dict:
    """4k动漫 线路：type 3 + csp_Anime4KGuard

    这个类跑在我们合并进饭太硬 jar 的那个 jar 里：
      * 目录 -> 我们的静态 anime.json（含封面 + 详情）；
      * 详情/播放 -> 经 Init.loader() 转发给 jar 里饭太硬原生的夸克实现，
        cookie 与扫码登录也是同一套（见「🗂我的云盘┃配置」）。
    Cloud-drive 保持官方占位写法（这个键全线路共用，不乱塞地址）；
    想免扫码的话，把 "session" 填成返回 {"quarkCookie": ...} 的地址即可。
    """
    return {
        "key": "4k_anime",
        "name": "🎬4K动漫A┃夸克解析",
        "type": 3,
        "api": "csp_Anime4KGuard",
        "timeout": 30,
        "searchable": 1,
        "quickSearch": 1,
        "changeable": 0,
        "ext": {
            "Cloud-drive": "tvfan/Cloud-drive.txt",
            "data": DATA_BASE + "/anime.json",
            "data2": gh_wrap(DATA_RAW_RAW),
        },
    }


def merge(cfg: dict) -> dict:
    sites = list(cfg.get("sites") or [])
    sites = [s for s in sites if s.get("key") != "4k_anime"]      # 幂等：先去掉旧的
    at = 1
    for i, s in enumerate(sites):
        if s.get("key") in ANCHOR_KEYS:
            at = i + 1
            break
    sites.insert(at, build_line())
    cfg["sites"] = sites
    # `spider` 用**我们的合并 jar**：它就是「官方 jar（loader dex + assets/.so + 加密 guard）
    # + 我们两个类」重建出来的，所以
    #   - 官方那些 csp_*Guard 线路照旧能用（内容就是官方那份，只是多了我们两个类）；
    #   - 我们那条线（csp_Anime4KGuard）的类也在同一个 jar 里，不需要站点级 jar。
    # jar 现在随 public/ 发布，配置里的地址用 DATA_BASE（当前自定义域名）；
    cfg["spider"] = jar_spec(MERGED_JAR, "4k_anime_fty_merged.jar")
    cfg["_说明"] = "饭太硬官方配置（自动解析） + 4k_anime 线路（插在「我的云盘」之后）"
    cfg["_4k动漫"] = ("目录来自 " + DATA_BASE + "/anime.json（站点不含解析；data2 为 gh-proxy 备用数据源）；"
                      "详情/播放经 Init.loader() 转发给 jar 里饭太硬原生的夸克解析"
                      "（夸克登录见「我的云盘」）。本文件由 src/fetch_fty.py 自动生成。")
    cfg["_generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    return cfg


def publish_public_jars() -> list:
    """把 jar 的最新两份复制到 public/jar/h/，供自定义域名直接下载。"""
    src_dir = os.path.join(JAR_DIR, "h")
    dst_dir = os.path.join(ROOT, "public", "jar", "h")
    os.makedirs(dst_dir, exist_ok=True)
    keep = []
    seen = set()

    merged = os.path.join(JAR_DIR, "4k_anime_fty_merged.jar")
    if os.path.exists(merged):
        with open(merged, "rb") as fh:
            md5 = hashlib.md5(fh.read()).hexdigest()
        name = "4k_anime_fty_merged.%s.jar" % md5
        shutil.copyfile(merged, os.path.join(dst_dir, name))
        keep.append(name)
        seen.add(name)

    cands = sorted(glob.glob(os.path.join(src_dir, "4k_anime_fty_merged.*.jar")),
                   key=os.path.getmtime, reverse=True)
    for src in cands:
        if len(keep) >= 2:
            break
        name = os.path.basename(src)
        if name in seen:
            continue
        shutil.copyfile(src, os.path.join(dst_dir, name))
        keep.append(name)
        seen.add(name)

    for name in os.listdir(dst_dir):
        if name.endswith(".jar") and name not in seen:
            os.remove(os.path.join(dst_dir, name))
    return keep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="auto", choices=["auto", "official", "mirror"])
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    try:
        cfg, src = load_base(args.source)
    except Exception as exc:  # noqa: BLE001
        # 兜底：拿本地已有的配置当底稿（里面本来就是饭太硬那套站点，只是我们插过一条线，
        # merge() 会先把旧的那条删掉再插），这样站点抽风时也能把三份配置刷出来
        if not os.path.exists(args.out):
            print("[fty] ⚠️ 抓取失败（%s），且本地没有可用底稿，保留现有配置" % exc)
            return 0
        with open(args.out, encoding="utf-8") as fh:
            cfg = json.load(fh)
        src = "local(现有配置当底稿，抓取失败: %s)" % exc
        print("[fty] ⚠️ %s" % src)
    before = len(cfg.get("sites") or [])

    cfg_v = copy.deepcopy(cfg)
    merge(cfg_v)
    public_jars = publish_public_jars()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(cfg_v, fh, ensure_ascii=False, indent=1)

    # 同一份配置再写进 public/config/，让站点也能直接提供配置地址
    public_out = os.path.join(ROOT, "public", "config", os.path.basename(args.out))
    os.makedirs(os.path.dirname(public_out), exist_ok=True)
    with open(public_out, "w", encoding="utf-8") as fh:
        json.dump(cfg_v, fh, ensure_ascii=False, indent=1)

    line = [s for s in cfg_v["sites"] if s.get("key") == "4k_anime"][0]
    print("[fty] 来源: %s" % src)
    print("[fty] 站点 %d -> %d，前五个: %s"
          % (before, len(cfg_v["sites"]), [s.get("key") for s in cfg_v["sites"][:5]]))
    print("[fty] api=%s -> %s" % (line.get("api"), args.out))
    print("[fty] spider jar: %s" % cfg_v.get("spider"))
    print("[fty] public jars: %s" % ", ".join(public_jars))
    print("[fty] data: %s" % DATA_BASE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
