#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 public/index.html —— 浅色简洁的番剧浏览站（部署在自定义域名）

这个站点**不含任何解析功能**：没有服务端、没有 CMS 接口、没有扫码登录，
只做两件事：浏览表格里的番剧（封面/评分/年份/地区/简介）+ 复制配置地址。
解析和取流都在影视仓里完成（配置里的 4k动漫 线路转发给 jar 里饭太硬原生的夸克解析）。

页面特性：
  * 浅色简洁界面，封面卡片 + 分类/分组/搜索/排序，结果分页（不再把 793 条一次铺满）；
  * 点击卡片弹出详情（年份、地区、导演、声优、简介、网盘链接）；
  * 纯静态、零外部依赖，图片走仓库里的公开 cover/ 本地路径；
  * 移动端自适应。
"""

from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC_DIR = os.path.join(ROOT, "public")

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#f6f7fb">
<title>4K动漫 · 番剧列表</title>
<style>
:root{
  --bg:#f6f7fb;--card:#ffffff;--line:#e6e9f2;--fg:#1f2430;--dim:#667085;--dim2:#98a2b3;
  --pink:#ec4899;--purple:#8b5cf6;--cyan:#0e7490;--good:#16a34a;--warn:#d97706;
  --radius:14px;--shadow:0 10px 30px rgba(31,41,55,.08);
  --sans:-apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC","Microsoft YaHei",system-ui,sans-serif;
}
*{box-sizing:border-box}
[hidden]{display:none !important}
html{scroll-behavior:smooth}
body{
  margin:0;color:var(--fg);font:14px/1.6 var(--sans);background:var(--bg);
  background-image:
    radial-gradient(50% 38% at 8% 0%,rgba(236,72,153,.06),transparent 70%),
    radial-gradient(46% 34% at 92% 0%,rgba(139,92,246,.07),transparent 70%);
  background-attachment:fixed;min-height:100vh;overflow-x:hidden;
  -webkit-font-smoothing:antialiased;
}
body.modal-open{overflow:hidden}
a{color:#0e7490;text-decoration:none}
button,select,input{font:inherit}
button{cursor:pointer}
img{display:block}
.wrap{width:min(1240px,100% - 32px);margin-inline:auto}
#library,#usage{scroll-margin-top:80px}
.dim{color:var(--dim)}
::selection{background:rgba(236,72,153,.18)}

/* ---------- 顶部导航 ---------- */
.site-header{position:sticky;top:0;z-index:60;background:rgba(255,255,255,.88);
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  border-bottom:1px solid var(--line)}
.header-inner{display:flex;align-items:center;gap:18px;height:60px}
.brand{margin:0;font-size:18px;font-weight:800;letter-spacing:.2px;color:var(--fg);white-space:nowrap}
.brand a{color:inherit}
.nav-links{display:flex;gap:4px;margin-left:8px}
.nav-links a{color:var(--dim);padding:7px 12px;border-radius:9px;font-size:13px;transition:.18s}
.nav-links a:hover{color:var(--fg);background:#f1f3f9}
.header-actions{margin-left:auto;display:flex;align-items:center;gap:8px}

/* ---------- 按钮 ---------- */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;border:1px solid #dfe3ec;
  background:#fff;color:var(--fg);padding:9px 15px;border-radius:11px;font-size:13px;
  transition:.18s;white-space:nowrap;box-shadow:0 1px 2px rgba(31,41,55,.04)}
.btn:hover{border-color:#c9cfdd;background:#f8f9fc;transform:translateY(-1px)}
.btn.primary{border:none;background:linear-gradient(120deg,#ec4899,#8b5cf6);color:#fff;
  box-shadow:0 6px 16px rgba(236,72,153,.22)}
.btn.primary:hover{filter:brightness(1.05);box-shadow:0 8px 22px rgba(236,72,153,.28)}
.btn.ghost{background:#fff}
.btn.small{padding:6px 11px;border-radius:9px;font-size:12px}
.btn svg{width:15px;height:15px}
.filter-btn{height:42px;padding:0 13px;gap:5px;flex:0 0 auto}
.filter-badge{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;padding:0 5px;border-radius:999px;background:#ec4899;color:#fff;font-size:10.5px;font-weight:700;line-height:1}

/* ---------- 概览 ---------- */
.overview{padding:18px 0 4px}
.summary-inner{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.summary-text{margin:0;color:var(--dim);font-size:13px}
.source-up{color:#0e7490;font-weight:600;white-space:nowrap;text-decoration:none}
.update-summary{display:flex;flex-direction:column;gap:4px;min-width:0}
.update-line{display:flex;align-items:flex-start;gap:4px;line-height:1.6}
.update-label{font-weight:700;color:#be185d;white-space:nowrap}
.update-body{color:var(--dim);flex:1 1 auto;min-width:0}

/* ---------- 工具栏 ---------- */
.library{padding:10px 0 28px}
.toolbar{border:1px solid var(--line);background:#fff;
  border-radius:var(--radius);padding:14px;box-shadow:var(--shadow)}
.toolbar-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.search{position:relative;flex:1;min-width:200px}
.search svg{position:absolute;left:13px;top:50%;transform:translateY(-50%);width:16px;height:16px;color:var(--dim2)}
.search input{width:100%;height:42px;padding:0 38px 0 38px;border-radius:11px;border:1px solid var(--line);
  background:#f8f9fc;color:var(--fg);outline:none;transition:.18s}
.search input::placeholder{color:var(--dim2)}
.search input:focus{border-color:#f0a7c6;background:#fff;box-shadow:0 0 0 3px rgba(236,72,153,.10)}
.qclear{position:absolute;right:6px;top:50%;transform:translateY(-50%);width:30px;height:30px;border-radius:8px;
  border:none;background:transparent;color:var(--dim);font-size:17px;line-height:1}
.qclear:hover{background:#eef1f7;color:var(--fg)}
.tools{display:flex;gap:8px;flex-wrap:wrap}
select{height:42px;border-radius:11px;border:1px solid var(--line);background:#f8f9fc;color:var(--fg);
  padding:0 30px 0 12px;outline:none;appearance:none;-webkit-appearance:none;
  background-image:linear-gradient(45deg,transparent 50%,var(--dim) 50%),linear-gradient(135deg,var(--dim) 50%,transparent 50%);
  background-position:calc(100% - 17px) 18px,calc(100% - 12px) 18px;background-size:5px 5px,5px 5px;background-repeat:no-repeat;font-size:13px}
select:focus{border-color:#b8d4e6;background-color:#fff}
select option{background:#fff;color:var(--fg)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.chip{border:1px solid var(--line);background:#fff;color:var(--dim);padding:7px 13px;
  border-radius:999px;font-size:12.5px;transition:.18s}
.chip:hover{color:var(--fg);border-color:#c9cfdd}
.chip.on{background:#fdf2f8;border-color:#f3a8c8;color:#be185d}
.chip small{opacity:.65;margin-left:4px}
#cats{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-ms-overflow-style:none;padding-bottom:4px}
#cats::-webkit-scrollbar{display:none}
#cats .chip{flex:0 0 auto;font-size:14px;font-weight:700;padding:10px 15px}
.resultbar{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:16px 2px 12px;color:var(--dim);font-size:12.5px;flex-wrap:wrap}
.resultbar b{color:var(--fg)}
.result-left{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;min-width:0}
.list-title{margin:0;font-size:17px;line-height:1.3;color:var(--fg)}
.subchips{margin-top:10px;padding:0 0 4px;align-items:center;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-ms-overflow-style:none}
.subchips::-webkit-scrollbar{display:none}
.subchips .chip{flex:0 0 auto}
.filterbar{display:grid;gap:8px;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)}
.filter-row{display:flex;align-items:center;gap:8px;min-width:0}
.filter-row .sub-label{flex:0 0 auto}
.filter-row .filter-options{flex:1 1 auto;min-width:0}
.active-filters{margin-top:10px;padding-top:10px;border-top:1px dashed var(--line);align-items:center}
.active-filters .chip{flex:0 0 auto}
.sub-label{font-size:11px;color:var(--dim2);margin-right:2px;white-space:nowrap;flex:0 0 auto}
.chip.subchip{padding:5px 11px;font-size:12px}
.chip.filter-chip{padding:4px 10px;font-size:11px}
.filter-row .sub-label{font-size:10.5px}

/* ---------- 卡片网格 ---------- */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(154px,1fr));gap:18px 16px}
.card{position:relative;border:1px solid var(--line);background:var(--card);border-radius:13px;overflow:hidden;
  transition:transform .22s,border-color .22s,box-shadow .22s;cursor:pointer;animation:cardIn .34s ease both}
.card:hover{transform:translateY(-4px);border-color:#f0b8d0;box-shadow:0 14px 28px rgba(31,41,55,.12)}
.card:focus-visible{outline:2px solid #38bdf8;outline-offset:2px}
@keyframes cardIn{from{opacity:0;transform:translateY(8px)}}
.poster{position:relative;aspect-ratio:2/3;overflow:hidden;background:#edf0f6}
.poster img{width:100%;height:100%;object-fit:cover;transition:transform .45s ease,filter .45s}
.card:hover .poster img{transform:scale(1.045);filter:saturate(1.05)}
.poster::after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(15,23,42,.12) 0%,transparent 28%,transparent 66%,rgba(15,23,42,.62) 100%)}
.badges{position:absolute;inset:8px 8px auto 8px;display:flex;justify-content:space-between;gap:6px;z-index:2}
.badge{display:inline-flex;align-items:center;gap:3px;padding:3px 7px;border-radius:8px;font-size:10.5px;font-weight:700;
  background:rgba(15,23,42,.66);border:1px solid rgba(255,255,255,.18);backdrop-filter:blur(6px);color:#fff}
.badge.rate{color:#ffe08a;border-color:rgba(255,224,138,.34)}
.badge.res{color:#dff4ff;border-color:rgba(223,244,255,.30)}
.card-body{padding:10px 11px 11px}
.card-title{font-size:13px;font-weight:600;line-height:1.38;height:36px;margin:0;color:var(--fg);
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.card-meta{display:flex;justify-content:space-between;gap:8px;margin-top:7px;font-size:11px;color:var(--dim);white-space:nowrap;overflow:hidden}
.card-meta span{overflow:hidden;text-overflow:ellipsis}
.card-meta .drive{color:var(--dim2)}
.hover-icon{position:absolute;right:10px;bottom:10px;width:32px;height:32px;border-radius:10px;display:grid;place-items:center;
  background:rgba(236,72,153,.92);color:#fff;opacity:0;transform:translateY(6px) scale(.9);transition:.22s;z-index:3}
.card:hover .hover-icon{opacity:1;transform:none}
.hover-icon svg{width:15px;height:15px}

/* ---------- 空态/加载 ---------- */
.empty{padding:70px 20px;text-align:center;color:var(--dim);border:1px dashed #d7dce8;border-radius:var(--radius);margin-top:8px;background:#fff}
.empty strong{display:block;color:var(--fg);font-size:17px;margin-bottom:6px}
.loading{display:flex;flex-direction:column;align-items:center;gap:14px;padding:70px 20px;color:var(--dim)}
.spinner{width:34px;height:34px;border-radius:50%;border:3px solid #e7eaf2;border-top-color:#ec4899;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

/* ---------- 分页 ---------- */
.pager{display:flex;justify-content:center;align-items:center;gap:7px;flex-wrap:wrap;margin:30px 0 6px}
.pager button{min-width:38px;height:38px;padding:0 11px;border-radius:10px;border:1px solid var(--line);
  background:#fff;color:var(--dim);font-size:13px;transition:.16s}
.pager button:hover:not(:disabled){color:var(--fg);border-color:#c9cfdd;background:#f8f9fc}
.pager button.on{background:linear-gradient(120deg,#ec4899,#8b5cf6);border-color:transparent;color:#fff;
  box-shadow:0 6px 16px rgba(236,72,153,.24)}
.pager button:disabled{opacity:.38;cursor:not-allowed}
.pager .gap{color:var(--dim2);padding:0 2px}

/* ---------- 使用说明 ---------- */
.usage{display:grid;grid-template-columns:1.15fr .85fr;gap:16px;padding:8px 0 30px}
.usage-card{border:1px solid var(--line);border-radius:var(--radius);background:#fff;padding:20px;box-shadow:0 4px 16px rgba(31,41,55,.04)}
.usage-card h2{margin:0 0 12px;font-size:16px}
.steps{list-style:none;margin:0;padding:0;display:grid;gap:11px}
.steps li{display:flex;gap:11px;align-items:flex-start;color:var(--dim);font-size:12.5px}
.steps b{color:var(--fg)}
.step-no{flex:0 0 auto;width:22px;height:22px;border-radius:8px;display:grid;place-items:center;font-size:11px;font-weight:800;
  background:#fdf2f8;color:#be185d;border:1px solid #f3c6db}
.cfgbox{display:flex;gap:8px;align-items:center;margin-top:14px;flex-wrap:wrap}
.cfgbox code{flex:1;min-width:0;padding:9px 11px;border-radius:10px;border:1px solid var(--line);background:#f7f9fc;
  color:#0e7490;font-size:11.5px;word-break:break-all;font-family:ui-monospace,Menlo,Consolas,monospace;-webkit-user-select:all;user-select:all}
.usage-card p{margin:0 0 9px;color:var(--dim);font-size:12.5px}
.usage-card .usage-note{margin:12px 0 0;padding:9px 11px;border-radius:10px;background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:12px;line-height:1.6}
.step-note{display:block;margin-top:5px;color:var(--dim2);font-size:11.5px}
.usage-card p.source-line{font-size:11px}
.kbd{display:inline-block;padding:1px 6px;border-radius:5px;background:#f1f3f9;border:1px solid var(--line);font-size:11px;color:var(--fg)}

/* ---------- 页脚 ---------- */
footer{border-top:1px solid var(--line);margin-top:20px;padding:24px 0 46px;color:var(--dim2);font-size:12px}
.footer-inner{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;align-items:center}
footer a{color:var(--dim)}

/* ---------- 弹窗 ---------- */
.modal{position:fixed;inset:0;z-index:100;display:none;align-items:center;justify-content:center;padding:20px}
.modal.open{display:flex}
.modal-backdrop{position:absolute;inset:0;background:rgba(15,23,42,.42);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
.modal-panel{position:relative;z-index:1;width:min(820px,100%);max-height:min(84vh,840px);display:flex;flex-direction:column;overflow:hidden;
  border:1px solid var(--line);border-radius:18px;background:#fff;
  box-shadow:0 24px 70px rgba(15,23,42,.22);animation:modalIn .22s ease}
@keyframes modalIn{from{opacity:0;transform:translateY(12px) scale(.98)}}
.modal-close{align-self:flex-end;flex:0 0 auto;margin:10px 10px 0 0;z-index:4;width:34px;height:34px;border-radius:10px;
  border:1px solid var(--line);background:#fff;color:var(--fg);font-size:18px;line-height:1}
.modal-close:hover{background:#f1f3f9}
.modal-body{display:grid;grid-template-columns:190px 1fr;gap:18px;padding:4px 20px 20px;overflow:auto;flex:1 1 auto;min-height:0;-webkit-overflow-scrolling:touch}
.modal-cover{width:100%;aspect-ratio:2/3;object-fit:cover;border-radius:12px;border:1px solid var(--line);background:#edf0f6}
.modal-info h2{margin:0 0 6px;font-size:21px;line-height:1.3}
.modal-alias{color:var(--dim2);font-size:11.5px;margin-bottom:12px;line-height:1.5}
.modal-tags{display:flex;gap:7px;flex-wrap:wrap;margin-bottom:14px}
.tag{font-size:11px;padding:4px 9px;border-radius:999px;border:1px solid var(--line);background:#f8f9fc;color:var(--dim)}
.tag.hot{color:#b45309;border-color:#fde3b0;background:#fffaf0}
.tag.blue{color:#0e7490;border-color:#c7e7f5;background:#f2fafd}
.tag.pink{color:#be185d;border-color:#f3c6db;background:#fdf2f8}
.info-row{display:flex;gap:10px;margin:7px 0;font-size:12.5px}
.info-row b{flex:0 0 44px;color:var(--dim2);font-weight:500}
.info-row span{color:var(--dim);min-width:0;word-break:break-word}
.summary{margin-top:12px;padding-top:12px;border-top:1px solid var(--line);color:var(--dim);font-size:12.5px;
  line-height:1.7;white-space:pre-wrap;word-break:break-word;max-height:200px;overflow:auto}
.modal-actions{display:flex;gap:9px;flex-wrap:wrap;margin-top:16px}
.filter-panel{width:min(760px,100%);max-height:min(82vh,760px)}
.filter-body{flex:1 1 auto;min-height:0;overflow:auto;padding:0 20px 20px;-webkit-overflow-scrolling:touch}
.filter-body h2{margin:0 0 14px;font-size:18px}
.filter-section{margin-bottom:14px}
.filter-label{font-size:12px;color:var(--dim);margin-bottom:8px;font-weight:600}
.filter-options{display:flex;gap:8px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-ms-overflow-style:none;padding-bottom:4px}
.filter-options::-webkit-scrollbar{display:none}
.filter-options .chip{flex:0 0 auto}
.filter-actions{display:flex;gap:10px;margin-top:20px}
.filter-actions .btn{flex:1;height:44px;border-radius:999px;font-size:14px}

/* ---------- 回到顶部 / 提示 ---------- */
.to-top{position:fixed;right:18px;bottom:22px;z-index:70;width:42px;height:42px;border-radius:50%;border:1px solid var(--line);
  background:#fff;color:var(--fg);font-size:17px;box-shadow:0 6px 18px rgba(31,41,55,.12);opacity:0;pointer-events:none;transition:.22s}
.to-top.show{opacity:1;pointer-events:auto}
.to-top:hover{border-color:#f0a7c6;color:#be185d}

.toast{position:fixed;left:50%;bottom:28px;z-index:120;transform:translate(-50%,18px);opacity:0;pointer-events:none;
  padding:10px 16px;border-radius:12px;background:#fff;border:1px solid var(--line);
  color:var(--fg);font-size:12.5px;box-shadow:var(--shadow);transition:.22s}
.toast.show{opacity:1;transform:translate(-50%,0)}

@media (max-width:860px){
  .usage{grid-template-columns:1fr}
  .modal-body{grid-template-columns:170px 1fr;gap:16px}
}
@media (max-width:720px){
  .nav-links{display:none}
  .header-inner{height:56px}
  .wrap{width:calc(100% - 24px)}
  .overview{padding:14px 0 2px}
  .summary-inner{flex-direction:column;align-items:flex-start}
  .toolbar{padding:11px;border-radius:13px}
  .tools{width:100%}
  .tools select{flex:1;min-width:0}
  .header-actions .btn{padding:8px 11px;font-size:12px}
  .grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 9px}
  .card-body{padding:8px 8px 9px}
  .card-title{font-size:12px;height:34px}
  .card-meta{font-size:10.5px;margin-top:5px}
  .badges{inset:6px 6px auto 6px}
  .badge{font-size:9.5px;padding:2px 6px}
  .hover-icon{display:none}
  .usage{padding-bottom:20px}
  .modal{padding:0;align-items:flex-end}
  .modal-panel{width:100%;max-height:88vh;border-radius:18px 18px 0 0}
  .modal-close{margin:8px 8px 0 0}
  .modal-body{grid-template-columns:1fr;gap:12px;padding:2px 14px 18px}
  .modal-cover{max-width:132px;margin-inline:auto}
  .modal-info h2{font-size:18px}
  .modal-alias{font-size:11px;margin-bottom:8px}
  .modal-tags{gap:5px;margin-bottom:10px}
  .tag{font-size:10px;padding:3px 7px}
  .info-row{font-size:12px;margin:5px 0}
  .summary{max-height:150px;font-size:12px;line-height:1.65}
  .modal-actions{margin-top:12px;gap:7px}
  .filter-body{padding:2px 14px 18px}
  .filter-body h2{font-size:17px}
  .filter-options{flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px}
  .filter-actions .btn{height:42px}
  .filter-btn{padding:0 10px}
}
@media (prefers-reduced-motion:reduce){
  *{animation-duration:.001ms !important;animation-iteration-count:1 !important;transition-duration:.001ms !important}
  html{scroll-behavior:auto}
}
</style>
</head>
<body>
<header class="site-header">
  <div class="wrap header-inner">
    <h1 class="brand"><a href="#top">4K动漫</a></h1>
    <nav class="nav-links" aria-label="主导航">
      <a href="#library">番剧列表</a>
      <a href="#usage">使用说明</a>
    </nav>
    <div class="header-actions">
      <a class="btn" href="https://pan.quark.cn/s/bd846d39e22d" target="_blank" rel="noreferrer">下载 Newbox</a>
      <button class="btn primary" data-copy="cfgA" type="button">复制配置</button>
    </div>
  </div>
</header>

<section class="overview" id="top">
  <div class="wrap summary-inner">
    <div class="summary-text update-summary" id="summaryUpdates"></div>
  </div>
</section>

<main class="wrap library" id="library">
  <div class="toolbar">
    <div class="toolbar-row">
      <label class="search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/></svg>
        <input id="q" type="search" placeholder="搜索番名 / 别名 / 年份 / 声优" autocomplete="off" aria-label="搜索番剧">
        <button id="qclear" class="qclear" type="button" aria-label="清空搜索" hidden>×</button>
      </label>
      <div class="tools">
        <select id="sort" aria-label="排序方式">
          <option value="default">默认排序</option>
          <option value="score">评分从高到低</option>
          <option value="year">年份从新到旧</option>
          <option value="name">名称排序</option>
        </select>
        <select id="perpage" aria-label="每页数量">
          <option value="24">每页 24</option>
          <option value="48">每页 48</option>
          <option value="96">每页 96</option>
        </select>
      </div>
    </div>
    <div class="chips" id="cats" role="tablist" aria-label="分类"></div>
    <div class="chips subchips" id="subchips" aria-label="季度与分组"></div>
    <div class="filterbar" id="filterbar" aria-label="筛选">
      <div class="filter-row">
        <span class="sub-label">年代</span>
        <div class="filter-options" id="filterYears"></div>
      </div>
      <div class="filter-row">
        <span class="sub-label">类型</span>
        <div class="filter-options" id="filterGenres"></div>
      </div>
      <div class="filter-row">
        <span class="sub-label">评分</span>
        <div class="filter-options" id="filterScores"></div>
      </div>
    </div>
    <div class="chips active-filters" id="activeFilters" hidden></div>
  </div>

  <div class="resultbar">
    <div class="result-left">
      <h2 class="list-title" id="listTitle">番剧列表</h2>
      <span id="count">正在加载数据…</span>
    </div>
    <div id="pageinfo"></div>
  </div>

  <div id="grid" class="grid"></div>
  <div id="loading" class="loading"><div class="spinner"></div><span>正在加载番剧数据…</span></div>
  <div id="empty" class="empty" hidden><strong>没有找到匹配的番剧</strong><span>换个关键词，或清空筛选条件试试。</span></div>
  <nav class="pager" id="pager" aria-label="分页"></nav>
</main>

<section class="wrap usage" id="usage">
  <div class="usage-card">
    <h2>使用说明</h2>
    <ol class="steps">
      <li><span class="step-no">1</span><span><b>下载安装 TVBox 类盒子</b>，如 <a href="https://github.com/LuckyWDGS/YingShiCang/releases/latest" target="_blank" rel="noreferrer">影视仓</a>、<a href="https://pan.quark.cn/s/bd846d39e22d" target="_blank" rel="noreferrer">Newbox</a>（可点击下载）。</span></li>
      <li><span class="step-no">2</span><span><b>复制下方配置地址</b>，在影视仓「配置地址」中导入并加载。<span class="step-note">配置地址为<a href="https://www.xn--sss604efuw.cc/" target="_blank" rel="noreferrer">饭太硬接口</a>基础上修改</span></span></li>
      <li><span class="step-no">3</span><span>在影视仓「🗂我的云盘┃配置」里登录夸克网盘，或在视频详情弹窗内扫描二维码登录。</span></li>
    </ol>
    <p class="usage-note"><b>提示：</b>播放可能需要夸克会员；网盘容量不足或限速时，请自行扩容或开通会员。</p>
    <div class="cfgbox">
      <code id="cfgA"></code>
      <button class="btn small" data-copy="cfgA" type="button">复制</button>
    </div>
  </div>
  <div class="usage-card">
    <h2>关于本站</h2>
    <p>番剧条目来自在线表格，每天自动同步；封面、评分、年份、地区、导演与声优来自 Bangumi。</p>
    <p>本站只提供番剧索引，<b>不存储、不分发任何视频</b>，也不做解析或转码；所有视频都在第三方网盘上。</p>
    <p class="source-line">4k超分动漫来源：<a href="https://link3.cc/bipolar" target="_blank" rel="noreferrer">https://link3.cc/bipolar</a> <a class="source-up" href="https://space.bilibili.com/169515346" target="_blank" rel="noreferrer">@狂妄之人丶</a></p>
  </div>
</section>

<footer>
  <div class="wrap footer-inner">
    <span>4K动漫 · 番剧列表 · 数据更新于 <span id="footTime">—</span></span>
    <span>仅供索引展示 · 请遵守所在地区法律与网盘服务条款 · <a href="#top">回到顶部</a></span>
  </div>
</footer>

<div class="modal" id="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
  <div class="modal-backdrop" data-close></div>
  <div class="modal-panel">
    <button class="modal-close" type="button" data-close aria-label="关闭">×</button>
    <div class="modal-body" id="modalBody"></div>
  </div>
</div>

<button class="to-top" id="toTop" type="button" aria-label="回到顶部">↑</button>
<div class="toast" id="toast" role="status"></div>

<script>
const CFG_A = 'https://anime.huime.top/config/fty_with_4k_anime.json';
const PAGE_SIZES = [24, 48, 96];
const state = { anime: null, items: [], cat: '', group: null, q: '', sort: 'default', page: 1, perPage: 24,
  year: '', genre: '', score: '' };
const $ = (s) => document.querySelector(s);

function esc(s){
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function pad2(n){ return String(n).padStart(2, '0'); }
function scoreOf(it){
  const n = Number(it.vod_score);
  return n > 0 ? n.toFixed(1) : '';
}
function picOf(it){ return it.cover_local || ('cover/' + it.id + '.png'); }
function safeUrl(u){ return /^https?:\/\//i.test(String(u || '')) ? u : '#'; }
function scrollToLibrary(){
  const y = $('#library').getBoundingClientRect().top + window.scrollY - 78;
  window.scrollTo({top: Math.max(0, y), behavior: 'smooth'});
}

function readUrl(){
  const p = new URLSearchParams(location.search);
  const cat = p.get('cat') || '';
  state.cat = cat;
  state.q = p.get('q') || '';
  state.sort = p.get('sort') || 'default';
  state.page = Math.max(1, parseInt(p.get('page') || '1', 10) || 1);
  state.perPage = PAGE_SIZES.includes(parseInt(p.get('per') || '', 10)) ? parseInt(p.get('per'), 10) : 24;
  state.year = p.get('year') || '';
  state.genre = p.get('genre') || '';
  state.score = p.get('score') || '';
  const g = p.get('group');
  state.group = g === null ? null : (g === '__empty__' ? '' : g);
}
function writeUrl(){
  const p = new URLSearchParams();
  if (state.cat) p.set('cat', state.cat);
  if (state.group !== null) p.set('group', state.group || '__empty__');
  if (state.q) p.set('q', state.q);
  if (state.year) p.set('year', state.year);
  if (state.genre) p.set('genre', state.genre);
  if (state.score) p.set('score', state.score);
  if (state.sort !== 'default') p.set('sort', state.sort);
  if (state.page > 1) p.set('page', String(state.page));
  if (state.perPage !== 24) p.set('per', String(state.perPage));
  const qs = p.toString();
  try{ history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '')); }catch(e){}
}

function filterOptionData(){
  const years = new Map(), genres = new Map();
  const scores = {9: 0, 8: 0, 7: 0, 6: 0};
  for (const it of state.items){
    const y = String(it.vod_year || '');
    if (/^\d{4}$/.test(y) && Number(y) >= 1900 && Number(y) <= 2100) years.set(y, (years.get(y) || 0) + 1);
    for (const g of String(it.vod_genres || '').split('、')){
      if (g) genres.set(g, (genres.get(g) || 0) + 1);
    }
    const sc = Number(it.vod_score) || 0;
    for (const t of [9, 8, 7, 6]) if (sc >= t) scores[t]++;
  }
  const yearsSorted = [...years.keys()].sort((a, b) => {
    const na = Number(a), nb = Number(b);
    if (!isNaN(na) && !isNaN(nb)) return nb - na;
    return String(b).localeCompare(String(a));
  });
  const genresSorted = [...genres.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-Hans-CN'));
  return { years, genres, scores, yearsSorted, genresSorted };
}
function renderFilterPanel(){
  const d = filterOptionData();
  const chip = (key, value, label, count, active) =>
    `<button class="chip filter-chip ${active ? 'on' : ''}" type="button" data-filter-key="${key}" data-filter-value="${esc(value)}">${esc(label)}${count != null ? `<small>${count}</small>` : ''}</button>`;
  const ids = ['filterYears', 'filterGenres', 'filterScores'];
  const scroll = {};
  ids.forEach(id => { const el = document.getElementById(id); if (el) scroll[id] = el.scrollLeft; });
  $('#filterYears').innerHTML = chip('year', '', '全部', null, state.year === '') +
    d.yearsSorted.map(y => chip('year', y, y, d.years.get(y), state.year === y)).join('');
  $('#filterGenres').innerHTML = chip('genre', '', '全部', null, state.genre === '') +
    d.genresSorted.map(([g, c]) => chip('genre', g, g, c, state.genre === g)).join('');
  $('#filterScores').innerHTML = chip('score', '', '全部', null, state.score === '') +
    [9, 8, 7, 6].map(t => chip('score', String(t), t + '分以上', d.scores[t], String(state.score) === String(t))).join('');
  ids.forEach(id => { const el = document.getElementById(id); if (el) el.scrollLeft = scroll[id] || 0; });
}function renderActiveFilters(){
  const active = [];
  if (state.year) active.push({ key: 'year', label: '年代：' + state.year });
  if (state.genre) active.push({ key: 'genre', label: '类型：' + state.genre });
  if (state.score) active.push({ key: 'score', label: '评分：' + state.score + '分以上' });
  const wrap = $('#activeFilters');
  if (!wrap) return;
  if (!active.length){ wrap.hidden = true; wrap.innerHTML = ''; return; }
  wrap.hidden = false;
  wrap.innerHTML = '<span class="sub-label">筛选</span>' +
    active.map(a => `<button class="chip subchip" type="button" data-clear-filter="${a.key}">${esc(a.label)} ×</button>`).join('') +
    '<button class="chip subchip" type="button" data-clear-all="1">清除筛选</button>';
}
function syncBodyLock(){
  const open = $('#modal').classList.contains('open');
  document.body.classList.toggle('modal-open', open);
}

function setIcons(){}
function toast(msg){
  const el = $('#toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 1800);
}
async function copyText(text){
  try{
    await navigator.clipboard.writeText(text);
    toast('已复制到剪贴板');
  }catch(e){
    toast('复制失败，请长按地址复制');
  }
}
function shortGroup(name, cat){
  if (!name) return '普通资源';
  if (cat === '每周更新'){
    const m = name.match(/(\d{4})年\s*(\d{1,2})月/);
    return m ? (m[1] + '年' + m[2] + '月') : name.replace(/[（(].*$/, '').slice(0, 16);
  }
  return name;
}

function renderCats(){
  const nav = $('#cats');
  const cats = state.anime.categories.map(c => ({name:c.name, label:c.name, count:c.count}));
  nav.innerHTML = cats.map(c =>
    `<button class="chip ${state.cat === c.name ? 'on' : ''}" type="button" role="tab"
      aria-selected="${state.cat === c.name}" data-cat="${esc(c.name)}">${esc(c.label)}<small>${c.count}</small></button>`
  ).join('');
}
function renderGroupChips(){
  const wrap = $('#subchips');
  // 季度/分组是分类的下一级：只有选中具体分类后才显示子选项
  if (!state.cat){
    wrap.hidden = true; wrap.innerHTML = ''; return;
  }
  const cat = state.cat;
  const catObj = state.anime.categories.find(c => c.name === cat);
  const groups = catObj ? catObj.groups.filter(g => (g.count != null ? g.count : (g.items ? g.items.length : 0)) > 0) : [];
  const label = cat === '每周更新' ? '季度' : (cat === '已经完结 合集' ? '合集' : '分组');
  // 当前选中的分组不属于这个分类时清掉
  if (state.group !== null && catObj &&
      !catObj.groups.some(g => (g.name || '') === state.group)) state.group = null;
  const meaningful = groups.length && !(groups.length === 1 && !groups[0].name);
  if (!meaningful){
    wrap.hidden = true; wrap.innerHTML = ''; return;
  }
  wrap.hidden = false;
  let html = `<span class="sub-label">${label}</span>`;
  html += `<button class="chip subchip ${state.group === null ? 'on' : ''}" type="button"
    data-sub="__all__" data-cat-jump="${esc(cat)}">所有${esc(label)}</button>`;
  html += groups.map(g => {
    const value = g.name ? g.name : '__empty__';
    const active = state.group !== null && state.group === (g.name || '');
    return `<button class="chip subchip ${active ? 'on' : ''}" type="button"
      data-sub="${esc(value)}" data-cat-jump="${esc(cat)}" title="${esc(g.name || '普通资源')}">
      ${esc(shortGroup(g.name, cat))}<small>${g.count != null ? g.count : (g.items ? g.items.length : 0)}</small></button>`;
  }).join('');
  wrap.innerHTML = html;
}

function pageTitle(){
  if (state.q.trim()) return '搜索结果';
  if (!state.cat) return '番剧';
  if (state.group === null) return state.cat;
  const catObj = state.anime.categories.find(c => c.name === state.cat);
  const g = catObj ? catObj.groups.find(x => (x.name || '') === state.group) : null;
  const label = g ? shortGroup(g.name, state.cat) : (state.group || '普通资源');
  return state.cat + ' · ' + label;
}
function filtered(){
  const kw = state.q.trim().toLowerCase();
  const cat = state.cat;
  const group = state.group;
  const year = state.year, genre = state.genre, minScore = Number(state.score) || 0;
  const list = state.items.filter(it => {
    if (cat && it.category !== cat) return false;
    if (group !== null && (it.group || '') !== group) return false;
    if (year && String(it.vod_year || '') !== year) return false;
    if (genre && !String(it.vod_genres || '').split('、').includes(genre)) return false;
    if (minScore && (Number(it.vod_score) || 0) < minScore) return false;
    if (kw){
      const hay = [it.name, it.vod_alias, it.vod_year, it.vod_area, it.vod_director,
        it.vod_actor, it.group, it.category, it.model].join(' ').toLowerCase();
      if (!hay.includes(kw)) return false;
    }
    return true;
  });
  if (state.sort === 'score'){
    list.sort((a,b) => (Number(b.vod_score) || 0) - (Number(a.vod_score) || 0));
  }else if (state.sort === 'year'){
    list.sort((a,b) => String(b.vod_year || '').localeCompare(String(a.vod_year || '')));
  }else if (state.sort === 'name'){
    list.sort((a,b) => String(a.name).localeCompare(String(b.name), 'zh-Hans-CN'));
  }
  return list;
}

function cardHtml(it, index){
  const score = scoreOf(it);
  const sub = [it.vod_year, it.vod_area].filter(Boolean).join(' · ') || (it.drive_name || '');
  return `<article class="card" tabindex="0" role="button" data-id="${esc(it.id)}"
      aria-label="${esc(it.name)}" style="animation-delay:${Math.min(index, 18) * 22}ms">
    <div class="poster">
      <img loading="lazy" decoding="async" src="${esc(picOf(it))}" alt="${esc(it.name)} 封面"
        onerror="this.onerror=null;this.src='cover/${esc(it.id)}.png'">
      <div class="badges">
        ${score ? `<span class="badge rate">★ ${score}</span>` : '<span></span>'}
        <span class="badge res">${esc(it.resolution || '')}</span>
      </div>
      <span class="hover-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14"/><path d="m13 6 6 6-6 6"/></svg>
      </span>
    </div>
    <div class="card-body">
      <h3 class="card-title" title="${esc(it.name)}">${esc(it.name)}</h3>
      <div class="card-meta"><span>${esc(sub)}</span><span class="drive">${esc(it.drive_name || '')}</span></div>
    </div>
  </article>`;
}

function pagerNumbers(cur, total){
  const set = new Set([1, total, cur - 1, cur, cur + 1]);
  const nums = [...set].filter(n => n >= 1 && n <= total).sort((a,b) => a - b);
  const out = []; let prev = 0;
  for (const n of nums){
    if (n - prev > 1) out.push('gap');
    out.push(n);
    prev = n;
  }
  return out;
}

let lastFiltered = [];
function render(){
  if (!state.anime) return;
  const list = filtered();
  lastFiltered = list;
  const total = list.length;
  const pages = Math.max(1, Math.ceil(total / state.perPage));
  if (state.page > pages) state.page = pages;
  if (state.page < 1) state.page = 1;

  const start = (state.page - 1) * state.perPage;
  const slice = list.slice(start, start + state.perPage);
  const grid = $('#grid');
  grid.innerHTML = slice.map(cardHtml).join('');
  $('#listTitle').textContent = pageTitle();
  renderActiveFilters();
  renderFilterPanel();
  $('#count').innerHTML = total ? `共 <b>${total}</b> 部` : '';
  $('#pageinfo').textContent = total ? `第 ${state.page} / ${pages} 页` : '';
  $('#empty').hidden = total > 0;
  $('#loading').style.display = 'none';
  if (!total){
    $('#empty').hidden = false;
  }

  const pager = $('#pager');
  if (pages <= 1){
    pager.innerHTML = '';
  }else{
    const nums = pagerNumbers(state.page, pages);
    pager.innerHTML =
      `<button type="button" data-page="${state.page - 1}" ${state.page === 1 ? 'disabled' : ''} aria-label="上一页">‹</button>`
      + nums.map(n => n === 'gap'
        ? '<span class="gap">…</span>'
        : `<button type="button" class="${n === state.page ? 'on' : ''}" data-page="${n}">${n}</button>`).join('')
      + `<button type="button" data-page="${state.page + 1}" ${state.page === pages ? 'disabled' : ''} aria-label="下一页">›</button>`;
  }
  writeUrl();
}

function goPage(n, scroll){
  const list = lastFiltered.length ? lastFiltered : filtered();
  const pages = Math.max(1, Math.ceil(list.length / state.perPage));
  state.page = Math.min(pages, Math.max(1, n));
  render();
  if (scroll) scrollToLibrary();
}

function openDetail(id){
  const it = state.items.find(x => x.id === id);
  if (!it) return;
  const score = scoreOf(it);
  const tags = [
    it.category ? `<span class="tag pink">${esc(it.category)}</span>` : '',
    it.group ? `<span class="tag">${esc(shortGroup(it.group, it.category))}</span>` : '',
    it.resolution ? `<span class="tag blue">${esc(it.resolution)}</span>` : '',
    it.drive_name ? `<span class="tag">${esc(it.drive_name)}</span>` : '',
    score ? `<span class="tag hot">★ ${score}</span>` : '',
    it.vod_year ? `<span class="tag">${esc(it.vod_year)}</span>` : '',
    it.vod_area ? `<span class="tag">${esc(it.vod_area)}</span>` : '',
  ].filter(Boolean).join('');
  const rows = [
    it.vod_director ? `<div class="info-row"><b>导演</b><span>${esc(it.vod_director)}</span></div>` : '',
    it.vod_actor ? `<div class="info-row"><b>声优</b><span>${esc(it.vod_actor)}</span></div>` : '',
  ].join('');
  const summary = (it.vod_content || '').trim();
  const bgmHref = it.vod_bgm_id
    ? `https://bgm.tv/subject/${encodeURIComponent(it.vod_bgm_id)}`
    : `https://bgm.tv/subject_search/${encodeURIComponent(it.name)}`;
  const sourceList = [it].concat(Array.isArray(it.sources) ? it.sources : []);
  const netdiskButtons = sourceList.map((src, idx) => {
    const href = safeUrl(src && src.share_url);
    if (!href || href === '#') return '';
    const label = sourceList.length > 1 ? `打开网盘 ${idx + 1}` : '打开网盘';
    return `<a class="btn primary" href="${esc(href)}" target="_blank" rel="noreferrer">${label}</a>`;
  }).join('');
  $('#modalBody').innerHTML = `
    <img class="modal-cover" src="${esc(picOf(it))}" alt="${esc(it.name)} 封面"
      onerror="this.onerror=null;this.src='cover/${esc(it.id)}.png'">
    <div class="modal-info">
      <h2 id="modalTitle">${esc(it.name)}</h2>
      ${it.vod_alias ? `<div class="modal-alias">${esc(it.vod_alias)}</div>` : ''}
      <div class="modal-tags">${tags}</div>
      ${rows}
      <div class="summary">${summary ? esc(summary) : '暂无简介。'}</div>
      <div class="modal-actions">
        ${netdiskButtons}
        <a class="btn ghost" href="${esc(bgmHref)}" target="_blank" rel="noreferrer">Bangumi页面</a>
      </div>
    </div>`;
  const modal = $('#modal');
  modal.classList.add('open');
  syncBodyLock();
  modal.querySelector('.modal-close').focus({preventScroll: true});
}
function closeDetail(){
  $('#modal').classList.remove('open');
  syncBodyLock();
}

function bind(){
  $('#cats').addEventListener('click', e => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.cat = chip.dataset.cat || '';
    state.group = null;
    state.page = 1;
    renderCats(); renderGroupChips(); render();
    scrollToLibrary();
  });
  $('#subchips').addEventListener('click', e => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    const v = chip.dataset.sub;
    const jumpCat = chip.dataset.catJump || '每周更新';
    state.cat = jumpCat;
    state.group = v === '__all__' ? null : (v === '__empty__' ? '' : v);
    state.page = 1;
    renderCats(); renderGroupChips(); render();
    scrollToLibrary();
  });
  $('#sort').addEventListener('change', e => {
    state.sort = e.target.value; state.page = 1; render();
  });
  $('#perpage').addEventListener('change', e => {
    state.perPage = parseInt(e.target.value, 10) || 24;
    state.page = 1; render();
  });
  $('#filterbar').addEventListener('click', e => {
    const opt = e.target.closest('[data-filter-key]');
    if (!opt) return;
    const key = opt.dataset.filterKey;
    if (key === 'year' || key === 'genre' || key === 'score'){
      state[key] = opt.dataset.filterValue || '';
      state.page = 1;
      render();
    }
  });
  $('#activeFilters').addEventListener('click', e => {
    if (e.target.closest('[data-clear-all]')){
      state.year = ''; state.genre = ''; state.score = '';
      state.page = 1; render(); return;
    }
    const btn = e.target.closest('[data-clear-filter]');
    if (!btn) return;
    const key = btn.dataset.clearFilter;
    if (key === 'year' || key === 'genre' || key === 'score') state[key] = '';
    state.page = 1; render();
  });
  let qTimer;
  $('#q').addEventListener('input', e => {
    state.q = e.target.value;
    $('#qclear').hidden = !state.q;
    clearTimeout(qTimer);
    qTimer = setTimeout(() => { state.page = 1; render(); }, 220);
  });
  $('#qclear').addEventListener('click', () => {
    state.q = ''; state.page = 1;
    $('#q').value = ''; $('#qclear').hidden = true; render(); $('#q').focus();
  });
  $('#grid').addEventListener('click', e => {
    const card = e.target.closest('.card');
    if (card) openDetail(card.dataset.id);
  });
  $('#grid').addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const card = e.target.closest('.card');
    if (!card) return;
    e.preventDefault(); openDetail(card.dataset.id);
  });
  $('#pager').addEventListener('click', e => {
    const btn = e.target.closest('button[data-page]');
    if (!btn || btn.disabled) return;
    goPage(parseInt(btn.dataset.page, 10), true);
  });
  $('#modal').addEventListener('click', e => {
    if (e.target.closest('[data-close]')) closeDetail();
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if ($('#modal').classList.contains('open')) closeDetail();
  });
  document.addEventListener('click', e => {
    const btn = e.target.closest('[data-copy]');
    if (!btn) return;
    const target = document.getElementById(btn.dataset.copy);
    if (!target) return;
    copyText(target.textContent.trim());
  });
  const toTop = $('#toTop');
  window.addEventListener('scroll', () => {
    toTop.classList.toggle('show', window.scrollY > 600);
  }, {passive: true});
  toTop.addEventListener('click', () => window.scrollTo({top: 0, behavior: 'smooth'}));
}

function renderUpdates(updates){
  const box = $('#summaryUpdates');
  if (!box) return;
  const lines = (updates && Array.isArray(updates.lines)) ? updates.lines.filter(x => x && (x.label || x.text)) : [];
  if (!lines.length){ box.innerHTML = ''; return; }
  box.innerHTML = lines.map(line => {
    const label = esc(line.label || '');
    const body = esc(line.text || '');
    return `<div class="update-line"><span class="update-label">${label}：</span><span class="update-body">${body}</span></div>`;
  }).join('');
}
function fillStats(){
  const a = state.anime;
  const d = new Date(a.synced_at);
  if (!isNaN(d.getTime())){
    $('#footTime').textContent = d.toLocaleString('zh-CN');
  }
  $('#cfgA').textContent = CFG_A;
}

function normalizeSelection(){
  const anime = state.anime;
  if (!anime) return;
  if (state.score && !['9', '8', '7', '6'].includes(String(state.score))) state.score = '';
  if (state.year || state.genre){
    const opts = filterOptionData();
    if (state.year && !opts.years.has(state.year)) state.year = '';
    if (state.genre && !opts.genres.has(state.genre)) state.genre = '';
  }
  if (!state.cat || !anime.categories.some(c => c.name === state.cat)) state.cat = '';
  if (state.cat === ''){
    if (state.group === '') state.group = null;
    let owner = null;
    if (state.group){
      owner = anime.categories.find(c => c.groups.some(g => (g.name || '') === state.group));
    }
    if (owner) state.cat = owner.name;
    else {
      state.cat = (anime.categories[0] && anime.categories[0].name) || '';
      state.group = null;
    }
  }
  if (state.cat && state.group !== null){
    const catObj = anime.categories.find(c => c.name === state.cat);
    if (catObj && !catObj.groups.some(g => (g.name || '') === state.group)) state.group = null;
  }
}
function syncControls(){
  $('#q').value = state.q;
  $('#qclear').hidden = !state.q;
  $('#sort').value = ['default','score','year','name'].includes(state.sort) ? state.sort : 'default';
  $('#perpage').value = String(PAGE_SIZES.includes(state.perPage) ? state.perPage : 24);
}
function showListError(err){
  $('#loading').style.display = 'none';
  $('#grid').innerHTML = '';
  $('#count').textContent = '';
  $('#pageinfo').textContent = '';
  $('#pager').innerHTML = '';
  const empty = $('#empty');
  empty.hidden = false;
  empty.innerHTML = `<strong>数据载入失败</strong><span>${esc(err.message || err)}。请刷新页面重试。</span>`;
}
async function init(){
  readUrl();
  bind();
  try{
    const anime = await fetch('anime.json?t=' + Date.now()).then(r => {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
    state.anime = anime;
    state.items = anime.items || [];
    renderUpdates(anime.updates);
    fillStats();
    normalizeSelection();
    syncControls();
    renderCats();
    renderGroupChips();
    render();
  }catch(err){
    showListError(err);
  }
}
init();
</script>
</body>
</html>
"""


def main():
    os.makedirs(PUBLIC_DIR, exist_ok=True)
    out = os.path.join(PUBLIC_DIR, "index.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(HTML)
    print("✅ 生成 %s（%d 字节）—— 番剧浏览站" % (out, len(HTML.encode("utf-8"))))


if __name__ == "__main__":
    main()
