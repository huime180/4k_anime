# 实现流程

从在线表格到可导入配置的完整链路。每一步都可单独执行，也可由 `.github/workflows/sync.yml` 串联。

## 一、总览

| 步骤 | 命令 | 产物 |
| --- | --- | --- |
| 1 同步两份在线表格 | `python3 src/sync_table.py` | `data/anime.json`（合并第二来源）、`data/doc2.json`（第二来源缓存） |
| 2 补全封面与详情 | `python3 src/enrich.py --jobs 4` | `data/meta.json` |
| 3 合集条目改指二级目录 | `python3 src/subfolder.py` | 条目和来源增加 `subfolder` / `subfolder_fid` / `share_url`；`public/tree/<pwd>.json` |
| 3b 补全动漫类型 | `python3 src/fetch_genres.py --jobs 4` | `data/meta.json` 增加 `genres` / `bgm_tags` |
| 4 重建合并 jar | `python3 src/fetch_upstream_jar.py && bash build_spider.sh` | `jar/4k_anime_fty_merged.jar`、`jar/h/<...>.<md5>.jar` |
| 5 生成配置 | `python3 src/fetch_fty.py` | `config/fty_with_4k_anime.json`、`public/config/fty_with_4k_anime.json` |
| 6 导出静态数据 | `python3 src/export_data.py` | `public/anime.json`、`public/meta.json`、`public/cover/` |
| 7 生成主页 | `python3 src/build_web.py` | `public/index.html` |
| 8 配置自检 | `python3 src/check_config.py` | 退出码（非 0 即阻断提交） |

顺序中有两处依赖：第 4 步必须早于第 5 步（配置里写的 jar md5 要对应刚构建出的文件）；第 6 步必须早于第 7 步（主页读取导出的 JSON）。

## 二、步骤一：同步在线表格

`src/sync_table.py` 抓取在线表格（Luckysheet），横向为 3 个数据块，每块 4 列（资源名称 / 使用模型 / 分辨率 / 网盘链接）：

| 块 | 分类 | 链接特征 |
| --- | --- | --- |
| 0 | 每周更新 | 一个季度合集共用一个分享，番名在分享内是子目录 |
| 1 | TV动画合集 | 每行一个独立分享 |
| 2 | 其余群友资源合集 | 每行一个独立分享 |

两处结构细节：

* 真正的链接不在单元格文本里，而在 `sheets[0].hyperlink`（键为 `"行_列"` 字符串）；
* 分类小标题是整行横向合并（`cs >= 2`）的横幅，不能仅依据「使用模型列为空」判断。

「每周更新」块里除了季度档，还混着已完结的专题合集。解析时会再按分组名拆分一次：带 `YYYY年MM月` 的季度档留在「每周更新」，Type-Moon、京都动画、高达、剧场版等没有年份月份的合集归入新的顶层分类「已经完结 合集」；空的「已经完结 合集」横幅只作为分类名，不再保留空分组。因此顶层分类是：每周更新 / 已经完结 合集 / TV动画合集 / 其余群友资源合集。

产物 `data/anime.json` 保存分类树与条目：`id`、`name`、`model`、`resolution`、`drive`、`drive_name`、`share_url`、`pwd_id`、`row`、`block`、`type_id`、`category`、`group`、`share_count`；多来源条目另有 `sources` 数组，保存额外来源的分享、文件和线路信息。

### 第二份 4K 动漫文档

`src/doc2.py` 另外抓取金山文档的公开只读分享（`https://www.kdocs.cn/l/cddJyg6ErEgr`，约 4.9MB 的 `.ksheet`），通过公开下载接口 `https://www.kdocs.cn/api/office/file/cddJyg6ErEgr/download` 获取；不依赖登录 Cookie。文件实际是 xlsx/zip 结构，脚本用标准库解析 `sharedStrings`、工作表单元格、合并区域和超链接。

* 左侧 `TV动画`（0-100 / 100-200 是分享批次）归入 `TV动画合集`；
* 右侧季度标题（`2026年十月新番…` 等）归入 `每周更新`，按年月对齐已有季度分组；
* 右侧合集标题（`京阿尼动画` / `型月世界观` / `动画电影`）并入已有的 `京都动画/京阿尼动画合集`、`Type-Moon 型月世界观动画`、`剧场版动画合集`；
* `光之美少女系列` 作为新增合集分组并入 `已经完结 合集`；
* `RealCUGAN PRO` 只是模型不同，条目仍归入 `TV动画合集`；`0-100` 等批次不作为可见分组。

合并逻辑在 `sync_table.py`：以「番名骨架 + 季数」作为重复键；与主文档（或第二文档内部）重复的番剧合并为一条，第二个来源存进 `item["sources"]`，不新增重复卡片。重复条目在详情页按来源顺序保留线路：`夸父原1、夸父智1、夸父原2、夸父智2`（更多来源依次递增）；取流前会把带序号的线路名还原成饭太硬认的 `夸父原 / 夸父智`。`data/doc2.json` 是第二来源的原始条目缓存，抓取失败时回退使用它。

季数识别除 `S2` / `第二季` / `2nd Season` 外，也识别标题末尾的裸数字续作（如「赛博朋克 边缘行者2」）；续作的 Bangumi meta 缓存使用带 `|sN` 的独立键，避免与第一季共用同一份年份/评分。

续作匹配 Bangumi 时，如果第二季官名与本季标题差异较大，会用第一季的官名/别名补充候选评分；匹配算法版本升级后会重试旧的 miss 记录。


## 三、步骤二：补全封面与详情

`src/enrich.py` 用 Bangumi v0 搜索匹配条目（结果自带别名 infobox），再取详情页补全年份、地区、导演、演员与别名，结果增量缓存到 `data/meta.json`（`--jobs N` 控制并发）。图片地址在 `_reachable()` 中统一归一化为主站域名 `https://bgm.tv/...`。

另外会给每个条目补 `genres`（由 Bangumi tags 里的常见动漫类型归并而来，如 奇幻 / 恋爱 / 战斗 / 机战）和 `bgm_tags`（前 20 个原始标签，方便以后调整白名单），供首页的类型筛选使用。已有缓存缺这两个字段时，`src/fetch_genres.py` 会按 Bangumi id 补抓；每个 id 只请求一次，失败则下次重试。

匹配时会对表格名称派生多档搜索词：去掉季数 / 合集 / 重制版等尾巴、括号里的别名、斜杠拆开的并列名、空格分段、副标题；仍然找不到时再用「去掉开头 2~3 个字」和 5/6 字滑窗兜底。打分同时看包含关系、字符二元组覆盖率与编辑距离，并优先采用正式名更接近的候选；短串只蹭到通用后缀不再算命中。安装 `zhconv` 时会把繁简统一，Bangumi 别名里的繁体写法也能对上。有候选但匹配失败的条目写入带版本号的 `miss`，算法升级或超过 30 天会重新尝试；无法匹配时保留原始链接（按整个分享列出），不写入推测结果。个别表格译名与 Bangumi 正式名差异过大的条目可在 `src/enrich_overrides.json` 里按番名映射到 `bgm_id`（人工映射优先于自动匹配，且不受 miss 缓存阻挡）。

## 四、步骤三：合集条目改指二级目录

`src/subfolder.py` 对「多个条目共用一个分享」（`share_count > 1`）的情况，为每个条目找出分享内对应的二级目录：

1. 取分享令牌（`sharepage/token`），匿名列出根目录；
2. 归一化目录名与条目名：去掉括号（全角与半角）及其内容、`合集` / `全系列` / `剧场版`、`第N期/季/部`、数字与符号，并去掉末尾的 `part|season|s`；
3. 打分匹配：完全相同 3 分，包含关系 2 / 1.8 分，阈值 1.0；优先二级目录，其次更深层；
4. 命中后写入 `subfolder`（目录名）、`subfolder_fid`（目录 fid）与带 `#/list/share/<fid>` 的 `share_url`。

人工映射表 `src/subfolder_overrides.json` 用于个别名称差异较大的条目，脚本会校验映射目标必须在本分享内，否则不生效。
人工映射表 `src/subfolder_overrides.json` 用于个别名称差异较大的条目，脚本会校验映射目标必须在本分享内，否则不生效。

第二份文档的目录名通常带 `A 4k / B 4k` 前缀和 `全N季` 尾注，`_norm` 会先剥掉；严格匹配失败后，只对第二文档来源启用第一文档已有的 `pick()` 模糊兜底（相似度 ≥ 0.85），其余无法自动匹配的差异才落入 overrides。第一文档条目保持原严格规则。

列目录结果缓存在 `public/tree/<pwd>.json`，只含目录名、`file_num`、`synced_at`、`stoken` 与 `title`：`file_num` 未变化且未超过 7 天时直接复用。默认只列到二级目录（分享根 → 季度合集 → 番剧目录），不再逐个番剧目录列文件来判断是否含正片；一个 50 部番的季度分享只需约 2 次列表请求，缓存命中时整步几秒，需要刷新时通常也在数十秒内。确实需要按三级目录兜底时再运行 `python3 src/subfolder.py --deep`。仓库不保存剧集与文件清单。

## 五、步骤四：重建合并 jar

```bash
python3 src/fetch_upstream_jar.py   # 跟随官方 jar（伪装成 .jpg，带 ;md5;），校验并解包到 work/merge/fty
bash build_spider.sh                # javac + d8 + 确定性打包
```

* `fetch_upstream_jar.py` 从官方配置的 `spider` 字段取地址与 md5，校验 md5 与 zip 头（`PK`），解包到 `work/merge/fty`；失败时保留现有目录并返回非 0，Action 据此跳过重建；
* `build_spider.sh` 编译 `spider/src`（`-source 8 -target 8`，桩类仅参与编译），用 d8 以 `--min-api 21` 将上游 `classes.dex` 与本项目的 `Anime4KGuard*.class` 合并，再连同 `assets/*.so`、`assets/*.guard`、`META-INF/MANIFEST.MF` 打包；
* `src/pack_jar.py` 固定条目顺序、时间戳（1980-01-01）与权限，使内容不变时 md5 不变；产物另存副本 `jar/h/4k_anime_fty_merged.<md5>.jar`，仅保留最新两份。

jar 的内部结构与适配细节见 [`fty-jar.md`](fty-jar.md)。

## 六、步骤五：生成配置

`src/fetch_fty.py` 抓取饭太硬官方配置（`/tv` 返回一张真 JPEG，`FF D9` 之后是 base64 文本，解码后为带 `//` 注释的 JSON，需要宽松解析；失败时回落到 GitHub 镜像或本地现有配置），在其基础上：

* 删除既有的 `4k_anime` 条目后重新插入到 `MDrive` 之后（幂等）；
* 写入线路 `build_line()`：`type 3`、`api csp_Anime4KGuard`、`ext.data` 指向 `DATA_BASE`（默认自定义域名）的 `anime.json`，`ext.data2` 指向 gh-proxy raw；
* 写入顶层 `spider`：指向 `DATA_BASE/jar/h/4k_anime_fty_merged.<md5>.jar;md5;<md5>`；`fetch_fty.py` 同时把最新两份 jar 复制到 `public/jar/h/`，由自定义域名直出。

输出唯一的配置文件 `config/fty_with_4k_anime.json`（官方全部线路 + 本项目一条线），并同步复制到 `public/config/fty_with_4k_anime.json`，供站点直接提供配置地址。

## 七、步骤六：导出静态数据

`src/export_data.py` 把 `data/` 导出为 `public/`：

* `anime.json`：分类树与条目（含封面、评分、年份、地区、导演、演员、简介、本地封面路径 `cover_local`、Bangumi 条目 id `vod_bgm_id` 与类型 `vod_genres`；合集条目附带二级目录信息）。其中 `vod_pic` 使用 `DATA_BASE` 指向的自定义域名封面地址，和影视仓的 `ext.data` 同源，不再绕 gh-proxy；网页本身使用 `cover_local` 相对路径；
* `meta.json`：站点统计与同步时间；
* `cover/bgm/<md5>.jpg`：封面镜像（Bangumi `common` 规格，约 12KB/张），未引用的图片自动清理；
* 不导出任何剧集或文件清单。

## 八、步骤七：生成主页

`src/build_web.py` 生成 `public/index.html`：浅色简洁风格的番剧浏览站，浏览器端读取 `anime.json`。页面标题就是四个分类：每周更新 / 已经完结 合集 / TV动画合集 / 其余群友资源合集（不显示「全部」）；每周更新下再选季度，已经完结 合集下再选 Type-Moon、京都动画、高达、剧场版等合集。支持按年代 / 类型（Bangumi 标签）/ 评分筛选、搜索 / 排序、分页浏览、详情弹窗（年份、地区、导演、声优、简介、网盘链接与 Bangumi 页面）与配置地址复制；页面顶部读取 `anime.json` 的 `updates`（文档里的昨日/今日更新）；页面最下方来源链接后固定显示可点击的 @狂妄之人丶（B 站空间主页），该链接静态写死，不参与更新解析；没有服务端、CMS 接口或登录页。封面使用 `export_data.py` 写入的本地 `cover_local` 路径，不依赖外站图片 CDN。

## 九、步骤八：配置自检

`src/check_config.py` 检查配置里出现的每个 `csp_X` 是否在 jar 的 dex 中存在对应类：本项目自己的类是硬错误，饭太硬自家的类缺失仅提示（官方配置中亦有此类情况，客户端会跳过该条线）。不一致时返回非 0，阻断提交。

## 十、自动同步

`.github/workflows/sync.yml` 的触发条件：每天 04:00 UTC（北京 12:00）、手动触发、以及推送涉及 `src/**`、`spider/**` 或工作流本身的改动。工作流会先安装可选的 `zhconv`（装不上则自动跳过繁简转换）。

执行顺序：同步主表格与第二份 4K 动漫文档 → 补全封面与详情 → 合集条目改指二级目录 → 跟随官方 jar 重建合并 jar → 生成配置 → 补全动漫类型 → 导出静态数据 → 生成主页 → 自检 → 提交（定时同步单提交强推；普通触发正常提交）。

定时自动同步采用**单提交 + 强制推送**：用 orphan 分支重新提交全部文件，再 `git push --force origin HEAD:main`（无变化时在提交消息里注明），远端历史只保留最新一次同步提交。普通 push / 手动触发则用正常 commit + push，保留历史。

其中第 2、3、5 步为 `continue-on-error`，抓取类操作失败时保留上一次的结果，避免一次网络抖动导致配置不可用。

## 十一、运行时链路（影视仓内）

| 环节 | 行为 |
| --- | --- |
| 目录 | 依次读取 `ext.data` / `data2`（自定义域名、gh-proxy raw），失败时回落到 GitHub raw 的 `anime.json` |
| 分类 / 筛选 | `homeContent` 只返回四个顶层分类（每周更新 / 已经完结 合集 / TV动画合集 / 其余群友资源合集），并通过 `filters` 下发各分类的二级筛选：每周更新是季度/年代/类型/评分，已经完结 合集是合集/年代/类型/评分，TV动画合集是年代/类型/评分，其余群友资源合集是分组/年代/类型/评分；`categoryContent` 按 App 回传的 `ext` 过滤后再分页 |
| 详情（有二级目录） | 从该二级目录开始列目录：含视频文件时直接生成剧集；仍为子目录时继续列取（上限 30 个子目录、深度 2）并合并；结果缓存 10 分钟 |
| 详情（无二级目录） | 转发给上游的 `Cloud_quark`，失败时如实说明原因并写入下次的简介提示 |
| 详情（已定位二级目录但目录为空） | 不再回退上游解析整个分享，直接返回诊断；重复来源中为空的来源跳过，避免 Newbox 卡住 |
| 播放 | 剧集标识 `4k:own:<pwd>:<上级目录 fid>:<文件 fid>`；点播时列取该文件所在目录一次（约 169 毫秒），取得当次 `share_fid_token`，构造上游所需的 tX JSON 后交由上游完成转存与直链获取 |

详情里由二级目录解析出的剧集标签会带上夸克返回的文件大小前缀，例如 `[69.43MB] SPs [MAI] ...`；目录/季前缀在大小之后。

详情返回前会把 `vod_play_url` 按季号、集号排序（支持 `S01E02`、`第1集`、`EP2`、`[03]`、`- 24`、`Part 2` 以及 `1.` / `4.` 这种分季前缀），并忽略文件名开头的 `[1.02GB]` 这类大小标记，多线路各自排序；这样既不会按文件大小乱排，也能避免夸克分享接口倒序返回时选集从最后一集开始显示。

二级目录里如果还有按季/画质分的子目录，所有分季/画质目录都保留，不按季数隐藏任何目录；播放列表按目录结构组 fid 分组、组内排序，SPs/OVA/特典等子目录归入所属季/画质组，不同目录结构不混排。这里不会根据剧集文件名做文字季数过滤。

## 十二、本地跑一遍

```bash
pip install -r requirements.txt   # 可选：装 zhconv 后番名匹配支持繁简转换
python3 src/sync_table.py
python3 src/enrich.py --jobs 4
python3 src/subfolder.py
python3 src/fetch_upstream_jar.py && bash build_spider.sh
python3 src/fetch_fty.py
python3 src/export_data.py
python3 src/build_web.py
python3 src/check_config.py
```

验证线路类（需本机 JDK 与 d8；`spider/test/` 下为独立可运行的检查程序）：

| 检查 | 内容 |
| --- | --- |
| `CheckOwnPlay` | 实时列目录生成剧集（99 集约 2090 毫秒）、缓存命中（0 毫秒）、点播文件定位（约 169 毫秒） |
| `CheckDetail` | 详情补全字段是否写入 |
| `CheckSubfolder` | 二级目录匹配结果 |
| `CheckMultiSource` | 重复番剧的夸父原1/2、夸父智1/2 线路合成 |
| `CheckEpisodeSort` | 剧集自然排序、混合字体包/特典不抛异常、同一线路按子目录分组排序、文件大小前缀 |

## 十三、目录结构

```
4k_anime/
├── src/
│   ├── sync_table.py            # 在线表格 → data/anime.json（分类解析 + 第二文档合并）
│   ├── doc2.py                  # 第二份金山文档抓取/解析/缓存
│   ├── source_utils.py          # 多来源条目的 share_count 统计
│   ├── subfolder.py             # 合集条目 → 二级目录匹配
│   ├── subfolder_overrides.json # 人工映射表（限本包生效）
│   ├── enrich.py                # Bangumi 封面与详情 → data/meta.json
│   ├── enrich_overrides.json    # 人工映射：表格译名 → Bangumi 条目 id
│   ├── genres.py                # Bangumi 标签 → 站内动漫类型
│   ├── fetch_genres.py          # 补全缺失的类型标签
│   ├── names.py                 # 番名归一化 / 相似度（enrich 与匹配共用）
│   ├── export_data.py           # data/ → public/（注入封面与详情、镜像图片）
│   ├── fetch_fty.py             # 抓饭太硬配置 + 插入 4k动漫线路（并写站点副本）
│   ├── fetch_upstream_jar.py    # 跟随官方 jar 并校验 md5
│   ├── pack_jar.py              # 确定性打包（固定时间戳 / 顺序 → md5 稳定）
│   ├── build_web.py             # 生成静态索引页 public/index.html
│   └── check_config.py          # 自检：配置里的 csp_X 必须在 jar 里
├── spider/
│   ├── src/…/Anime4KGuard.java  # 线路类（编译进合并 jar）
│   ├── src/{Init,DexClassLoader,Spider,Context}.java  # 编译用桩，不进 dex
│   └── test/                    # 独立检查程序
├── build_spider.sh              # javac + d8 + 合并打包
├── data/                        # 同步结果与缓存（anime.json / meta.json / upstream.json）
├── public/                      # 数据站根目录（自定义域名）
├── jar/h/                       # 合并 jar（文件名含内容 md5）
├── config/                      # 生成的配置（fty_with_4k_anime.json）
├── docs/                        # 文档
└── .github/workflows/sync.yml
```
