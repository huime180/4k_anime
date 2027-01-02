package com.github.catvod.spider;

import android.content.Context;
import com.github.catvod.crawler.Spider;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 4K动漫 · 配置 A：**解析全部交给饭太硬 jar 自己那套夸克实现**（配置里写 csp_Anime4KGuard）
 *
 * 详情页字段（年份 / 地区 / 导演 / 演员 / 简介）优先用我们静态 anime.json 里带的
 * （由 src/enrich.py 从 Bangumi 补全，构建时写进每个条目）；我们没有的字段
 * 就从饭太硬那条详情里借，两边都没有才留空。
 *
 * 目录数据是我们自己的静态 anime.json（可以挂在 Cloudflare Pages，站点本身不含解析）。
 * 详情/播放则直接调用解密 dex 里的 com.github.catvod.spider.Cloud_quark：
 *   * 线路名、播放地址原样透传 -> 就是玩偶哥哥那种
 *     http://127.0.0.1:<端口>/proxy/play/夸父盘/... 代理直链，播放器不需要 header；
 *   * 会话（Cookie / 扫码登录）由饭太硬那套负责：在「🗂我的云盘┃配置」里扫码最省事；
 *   * 可选：ext 里给 "session": "http://…/Cloud-drive.txt"（返回 {"quarkCookie": …} 的地址），
 *     就会用它初始化一次，省掉扫码。不给就纯靠 jar 自己的登录态。
 */
public class Anime4KGuard extends Spider {

    private static final String PC_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            + "AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/3.14.2 "
            + "Chrome/112.0.5615.165 Electron/24.4.1 Safari/537.36";

    // 目录数据回退链：ext.data / data2 / data3 -> GitHub raw（站点只有静态数据，没有服务端）
    private static final String RAW_DATA =
            "https://raw.githubusercontent.com/huime180/4k_anime/main/public/anime.json";
    private final java.util.List<String> extraUrls = new java.util.ArrayList<String>();

    private Context appContext = null;   // 转发给饭太硬自己的实现用
    private String extRaw = "";          // ext 原文，原样透传
    private String sessionUrl = "";      // 可选：ext.session，指向返回 {"quarkCookie": …} 的地址
    private Spider realQuark = null;     // 当前生效的 Cloud_quark 实例
    private Spider realPlain = null;     // 用配置 ext 原样初始化的实例（优先）
    private Spider realSession = null;   // 配置里没会话时，用 ext.session 补出来的实例
    private boolean plainTried = false, sessionTried = false;
    private String realReason = "未尝试";   // 饭太硬原生那条失败的原因（写进详情，方便排查）
    private String dataUrl = "";
    private boolean subfolderOnly = true;  // 合集分享只留本条目对应的那个目录（ext.subfolder=false 可关）
    private boolean ownPlay = true;        // 合集条目用「本地清单 + 饭太硬取流」（它自己解析整季会 OOM）
    private boolean ownPlayAlways = false; // ext.ownPlayAlways=true：所有合集都走本地清单
    private static final java.util.HashMap<String, Object[]> tkCache = new java.util.HashMap<String, Object[]>();
    private static J refTx = null;         // 参考模板：它自己解析小合集拿到的真实 id 结构
    private static boolean refTried = false;
    private static String refSample = "";
    String filterNote = "";                // 筛选结果，写进简介，在 App 里看得见
    private static String sharePwd = null, shareBody = null;
    private static long shareAt = 0;
    private J theirsMeta = null;         // 饭太硬那条详情的第一个条目（字段回填用）

    private static String dataCache = null;
    private static long dataCacheAt = 0;

    /* ===================== Spider 生命周期 ===================== */

    @Override
    public void init(Context context, String ext) {
        try {
            appContext = context;
            extRaw = ext == null ? "" : ext.trim();
            if (extRaw.startsWith("{")) {
                J o = J.parse(extRaw);
                dataUrl = o.str("data");
                String d2 = o.str("data2"), d3 = o.str("data3");
                if (!d2.isEmpty()) extraUrls.add(d2);
                if (!d3.isEmpty()) extraUrls.add(d3);
                sessionUrl = o.str("session");
                if (o.get("subfolder") != null && "false".equalsIgnoreCase(o.str("subfolder"))) {
                    subfolderOnly = false;
                }
                if (o.get("ownPlay") != null && "false".equalsIgnoreCase(o.str("ownPlay"))) {
                    ownPlay = false;
                }
                if (o.get("ownPlayAlways") != null && "true".equalsIgnoreCase(o.str("ownPlayAlways"))) {
                    ownPlayAlways = true;
                }
            } else if (!extRaw.isEmpty()) {
                dataUrl = extRaw;
            }
            extraUrls.add(RAW_DATA);
        } catch (Throwable t) {
            // 配置坏了不该让 app 崩
        }
    }

    @Override
    public void init(Context context) { }

    /** 目录数据（静态 anime.json），带 10 分钟内存缓存 */
    J data() throws Exception {
        long now = System.currentTimeMillis();
        if (dataCache != null && now - dataCacheAt < 600000) return J.parse(dataCache);
        java.util.List<String> urls = new java.util.ArrayList<String>();
        if (dataUrl != null && !dataUrl.isEmpty()) urls.add(dataUrl);
        urls.addAll(extraUrls);
        Exception last = null;
        for (String u : urls) {
            try {
                String body = http("GET", u, null, null, null);
                if (body != null && body.contains("\"items\"")) {
                    dataCache = body;
                    dataCacheAt = now;
                    return J.parse(dataCache);
                }
                last = new Exception("源不含 items: " + u);
            } catch (Exception e) {
                last = e;
            }
        }
        if (dataCache != null) return J.parse(dataCache);
        throw last == null ? new Exception("no data source") : last;
    }

    /* ===================== 影视仓筛选：四个大标题 + 二级筛选 ===================== */

    /** 只把 type_pid=0 的顶层分类给 App；季度/合集/分组都放进筛选里 */
    private static boolean isTopClass(J c) {
        String pid = c.str("type_pid");
        return pid.isEmpty() || "0".equals(pid);
    }

    /** 每周更新的分组名是「2026年10月(秋季档)番剧合集」，筛选里只显示成「2026年10月」 */
    private static String shortSeason(String name) {
        int yi = name.indexOf('年');
        int mi = yi >= 0 ? name.indexOf('月', yi) : -1;
        if (yi >= 4 && mi > yi) {
            int start = yi - 4;
            boolean digits = true;
            for (int i = start; i < yi; i++) if (!Character.isDigit(name.charAt(i))) digits = false;
            if (digits) return name.substring(start, mi + 1);
        }
        return name;
    }

    private static String groupLabel(String name, String category) {
        if (name == null || name.isEmpty()) return "普通资源";
        return "每周更新".equals(category) ? shortSeason(name) : name;
    }

    private static String option(String name, String value) {
        return "{\"n\":" + J.q(name) + ",\"v\":" + J.q(value) + "}";
    }

    private static String filterGroup(String key, String name, List<String[]> options) {
        StringBuilder sb = new StringBuilder();
        sb.append("{\"key\":").append(J.q(key))
          .append(",\"name\":").append(J.q(name))
          .append(",\"value\":[");
        for (int i = 0; i < options.size(); i++) {
            if (i > 0) sb.append(',');
            String[] o = options.get(i);
            sb.append(option(o[0], o[1]));
        }
        sb.append("]}");
        return sb.toString();
    }

    private static List<J> categoryItems(J d, String typeId) {
        List<J> out = new ArrayList<J>();
        for (J it : d.arr("items")) {
            if (typeId.equals(it.str("type_id_top"))) out.add(it);
        }
        return out;
    }

    private static List<String> filterYears(List<J> items) {
        HashSet<String> set = new HashSet<String>();
        for (J it : items) {
            String y = it.str("vod_year").trim();
            if (y.length() != 4) continue;
            try {
                int n = Integer.parseInt(y);
                if (n >= 1900 && n <= 2100) set.add(y);
            } catch (Throwable ignore) { }
        }
        List<String> out = new ArrayList<String>(set);
        Collections.sort(out, new Comparator<String>() {
            public int compare(String a, String b) { return b.compareTo(a); }
        });
        return out;
    }

    private static List<String> filterGenres(List<J> items) {
        HashMap<String, Integer> counts = new HashMap<String, Integer>();
        for (J it : items) {
            for (String g : it.str("vod_genres").split("、")) {
                g = g.trim();
                if (g.isEmpty()) continue;
                Integer n = counts.get(g);
                counts.put(g, n == null ? 1 : n + 1);
            }
        }
        List<Map.Entry<String, Integer>> list =
                new ArrayList<Map.Entry<String, Integer>>(counts.entrySet());
        Collections.sort(list, new Comparator<Map.Entry<String, Integer>>() {
            public int compare(Map.Entry<String, Integer> a, Map.Entry<String, Integer> b) {
                int c = b.getValue().compareTo(a.getValue());
                return c != 0 ? c : a.getKey().compareTo(b.getKey());
            }
        });
        List<String> out = new ArrayList<String>();
        for (Map.Entry<String, Integer> e : list) out.add(e.getKey());
        return out;
    }

    /** 给每个顶层分类生成 App 的 filters：季度/合集/分组 + 年代 + 类型 + 评分 */
    private static String filtersJson(J d) {
        StringBuilder sb = new StringBuilder("{");
        boolean firstCat = true;
        for (J cat : d.arr("categories")) {
            String typeId = cat.str("type_id");
            String catName = cat.str("name");
            List<J> items = categoryItems(d, typeId);
            if (items.isEmpty()) continue;

            List<String> groups = new ArrayList<String>();

            List<String[]> groupOpts = new ArrayList<String[]>();
            groupOpts.add(new String[]{"全部", ""});
            boolean anyNamed = false;
            for (J g : cat.arr("groups")) {
                if (g.arr("items").isEmpty()) continue;
                String gn = g.str("name");
                if (gn.isEmpty()) {
                    groupOpts.add(new String[]{"普通资源", "__empty__"});
                } else {
                    anyNamed = true;
                    groupOpts.add(new String[]{groupLabel(gn, catName), gn});
                }
            }
            if (anyNamed) {
                String gname = "每周更新".equals(catName) ? "季度"
                        : ("已经完结 合集".equals(catName) ? "合集" : "分组");
                groups.add(filterGroup("group", gname, groupOpts));
            }

            List<String> years = filterYears(items);
            if (!years.isEmpty()) {
                List<String[]> opts = new ArrayList<String[]>();
                opts.add(new String[]{"全部", ""});
                for (String y : years) opts.add(new String[]{y, y});
                groups.add(filterGroup("year", "年代", opts));
            }

            List<String> genres = filterGenres(items);
            if (!genres.isEmpty()) {
                List<String[]> opts = new ArrayList<String[]>();
                opts.add(new String[]{"全部", ""});
                for (String g : genres) opts.add(new String[]{g, g});
                groups.add(filterGroup("genre", "类型", opts));
            }

            List<String[]> scores = new ArrayList<String[]>();
            scores.add(new String[]{"全部", ""});
            scores.add(new String[]{"9分以上", "9"});
            scores.add(new String[]{"8分以上", "8"});
            scores.add(new String[]{"7分以上", "7"});
            scores.add(new String[]{"6分以上", "6"});
            groups.add(filterGroup("score", "评分", scores));

            if (groups.isEmpty()) continue;
            if (!firstCat) sb.append(',');
            firstCat = false;
            sb.append(J.q(typeId)).append(":[");
            for (int i = 0; i < groups.size(); i++) {
                if (i > 0) sb.append(',');
                sb.append(groups.get(i));
            }
            sb.append(']');
        }
        sb.append('}');
        return sb.toString();
    }

    private static boolean isAll(String v) {
        return v == null || v.trim().isEmpty() || "全部".equals(v.trim());
    }

    private static boolean matchesFilters(J it, HashMap<String, String> ext) {
        if (ext == null || ext.isEmpty()) return true;
        String group = ext.get("group");
        if (!isAll(group)) {
            String g = it.str("group");
            if ("__empty__".equals(group.trim())) {
                if (!g.isEmpty()) return false;
            } else if (!group.trim().equals(g)) {
                return false;
            }
        }
        String year = ext.get("year");
        if (!isAll(year) && !year.trim().equals(it.str("vod_year").trim())) return false;
        String genre = ext.get("genre");
        if (!isAll(genre)) {
            boolean hit = false;
            for (String g : it.str("vod_genres").split("、")) {
                if (genre.trim().equals(g.trim())) { hit = true; break; }
            }
            if (!hit) return false;
        }
        String score = ext.get("score");
        if (!isAll(score)) {
            double need = 0, have = 0;
            try { need = Double.parseDouble(score.trim()); } catch (Throwable ignore) { }
            try { have = Double.parseDouble(it.str("vod_score").trim()); } catch (Throwable ignore) { }
            if (have < need) return false;
        }
        return true;
    }

    /* ===================== 首页 / 分类 / 搜索 ===================== */

    @Override
    public String homeContent(boolean filter) {
        try {
            J d = data();
            StringBuilder sb = new StringBuilder("{\"class\":[");
            boolean first = true;
            for (J c : d.arr("classes")) {
                if (!isTopClass(c)) continue;
                if (!first) sb.append(',');
                first = false;
                sb.append("{\"type_id\":").append(J.q(c.str("type_id")))
                  .append(",\"type_name\":").append(J.q(c.str("type_name")))
                  .append(",\"type_pid\":\"0\"}");
            }
            sb.append("],\"filters\":").append(filtersJson(d)).append(",\"list\":[");
            List<J> all = d.arr("items");
            for (int i = 0; i < Math.min(24, all.size()); i++) {
                if (i > 0) sb.append(",");
                sb.append(brief(all.get(i)));
            }
            sb.append("]}");
            return sb.toString();
        } catch (Throwable t) {
            return "{\"class\":[],\"filters\":{},\"list\":[]}";
        }
    }

    @Override
    public String categoryContent(String tid, String pg, boolean filter, HashMap<String, String> ext) {
        try {
            int page = 1;
            try { page = Math.max(1, Integer.parseInt(pg)); } catch (Throwable ignore) { }
            int limit = 24;
            J d = data();
            List<J> hits = new ArrayList<J>();
            for (J it : d.arr("items")) {
                if (!"4k_all".equals(tid)) {
                    String top = it.str("type_id_top"), own = it.str("type_id");
                    if (!tid.equals(top) && !tid.equals(own)) continue;
                }
                if (!matchesFilters(it, ext)) continue;
                hits.add(it);
            }
            int total = hits.size();
            int from = (page - 1) * limit, to = Math.min(total, from + limit);
            StringBuilder sb = new StringBuilder();
            sb.append("{\"page\":").append(page)
              .append(",\"pagecount\":").append(total / limit + 1)
              .append(",\"limit\":").append(limit)
              .append(",\"total\":").append(total)
              .append(",\"list\":[");
            for (int i = from; i < to; i++) {
                if (i > from) sb.append(",");
                sb.append(brief(hits.get(i)));
            }
            sb.append("]}");
            return sb.toString();
        } catch (Throwable t) {
            return "{\"page\":1,\"pagecount\":1,\"limit\":24,\"total\":0,\"list\":[]}";
        }
    }

    @Override
    public String searchContent(String key, boolean quick) {
        try {
            J d = data();
            StringBuilder sb = new StringBuilder("{\"list\":[");
            int n = 0;
            for (J it : d.arr("items")) {
                if (it.str("name").toLowerCase().contains(key.toLowerCase())) {
                    if (n++ > 0) sb.append(",");
                    sb.append(brief(it));
                    if (n >= 60) break;
                }
            }
            return sb.append("]}").toString();
        } catch (Throwable t) {
            return "{\"list\":[]}";
        }
    }

    private String brief(J it) {
        return "{\"vod_id\":\"4k:" + Json.esc(it.str("id")) + "\""
                + ",\"vod_name\":" + J.q(it.str("name"))
                + ",\"vod_pic\":" + J.q(it.str("vod_pic"))
                + ",\"vod_remarks\":" + J.q(it.str("resolution") + " · " + it.str("drive_name"))
                + ",\"type_name\":" + J.q(it.str("group").isEmpty() ? it.str("category") : it.str("group"))
                + ",\"vod_year\":" + J.q(it.str("vod_year"))
                + "}";
    }

    /* ===================== 详情 / 播放：全交给饭太硬原生 ===================== */

    @Override
    public String detailContent(List<String> ids) {
        try {
            String id = ids.get(0).replace("4k:", "");
            J item = null;
            for (J it : data().arr("items")) if (it.str("id").equals(id)) { item = it; break; }
            if (item == null) return fail("找不到该条目");
            // 合并重复番剧：主条目 + 额外来源，详情里保留夸父原1/2、夸父智1/2
            List<J> extraSources = item.arr("sources");
            if (!extraSources.isEmpty()) {
                String multi = multiDetail(item, id, extraSources);
                if (multi != null) return multi;
            }
            String pwd = item.str("pwd_id");
            if (pwd.isEmpty()) {
                return oneItem(item, id, "诊断", "点我看原因$4k:diag",
                        "该条目不是夸克分享（网盘：" + item.str("drive_name") + "），这条线只吃夸克分享");
            }

            // 合集条目：直接用构建时列好的清单出剧集（不叫它解析整季 —— 大合集它会 OOM），
            // 播放时再把这一条文件交给它自己的取流接口
            String[] mine = ownDetail(item);
            if (mine != null) return detailJson(item, id, mine);
            // 有二级目录但目录内为空：直接给诊断，不回退上游解析整个分享（大合集会卡死）
            if (isResolvedCollection(item)) {
                String why = "二级目录"
                        + (item.str("subfolder").isEmpty() ? "" : "「" + item.str("subfolder") + "」")
                        + "没有视频文件或无法列出（已跳过整包解析，避免 Newbox 卡住）";
                return oneItem(item, id, "诊断", "点我看原因$4k:diag", why);
            }

            // 链接优先用条目里的 share_url：合集条目在同步时已经改指到「二级目录」
            // （https://pan.quark.cn/s/<pwd>#/list/share/<fid>），这样只会列这一部番
            String shareUrl = item.str("share_url");
            if (shareUrl.isEmpty()) shareUrl = "https://pan.quark.cn/s/" + pwd;
            String[] theirs = realDetail2(shareUrl, item.str("name"));
            if (theirs == null) {
                // 失败也返回一条「诊断条目」：原因写在简介里，App 里能直接看到
                // （否则 list 为空，客户端只显示「视频线路加载失败」，什么都查不到）
                String why = "解析没出播放列表：" + realReason
                        + "。可先到「🗂我的云盘┃配置」里扫码登录夸克，或在 ext 里加 session 地址";
                return oneItem(item, id, "诊断", "点我看原因$4k:diag", why);
            }
            return detailJson(item, id, subfolder(item, theirs));
        } catch (Throwable t) {
            return fail("详情解析失败：" + t);
        }
    }

    /** 多来源条目的详情：逐个来源解析，失败来源跳过；全部失败返回 null 让上层走诊断。 */
    String multiDetail(J item, String id, List<J> extras) {
        List<String[]> results = new ArrayList<String[]>();
        results.add(sourceDetail(item));
        for (J src : extras) results.add(sourceDetail(sourceItem(item, src)));
        // 只有主来源成功（第二来源目录为空等）时，直接用 夸父原/夸父智 原始线路，
        // 不强行显示带来源序号的“夸父原1”，更贴近第一份文档的行为。
        boolean extraOk = false;
        for (int i = 1; i < results.size(); i++) if (results.get(i) != null) extraOk = true;
        if (results.get(0) != null && !extraOk) return detailJson(item, id, results.get(0));
        String[] merged = combineSourceLines(results);
        if (merged == null) return null;
        return detailJson(item, id, merged);
    }

    /** 把某个来源的 share_url/subfolder 套到主条目上，生成临时条目。 */
    J sourceItem(J parent, J src) {
        if (src == null) return parent;
        StringBuilder sb = new StringBuilder();
        sb.append("{\"name\":").append(J.q(src.str("name")));
        sb.append(",\"pwd_id\":").append(J.q(src.str("pwd_id")));
        sb.append(",\"share_url\":").append(J.q(src.str("share_url")));
        sb.append(",\"share_count\":").append(J.q(src.str("share_count")));
        sb.append(",\"subfolder\":").append(J.q(src.str("subfolder")));
        sb.append(",\"subfolder_fid\":").append(J.q(src.str("subfolder_fid")));
        sb.append(",\"vod_alias\":").append(J.q(parent.str("vod_alias")));
        sb.append(",\"match_aliases\":").append(J.q(src.str("match_aliases")));
        sb.append("}");
        return J.parse(sb.toString());
    }

    /** 是否已经定位到某个二级目录的合集条目。 */
    private static boolean isResolvedCollection(J item) {
        if (item == null) return false;
        if (item.str("pwd_id").isEmpty()) return false;
        long count = 1;
        try { count = Long.parseLong(item.str("share_count")); } catch (Throwable ignore) { }
        if (count <= 1) return false;
        return !item.str("subfolder_fid").isEmpty() || !item.str("subfolder").isEmpty();
    }

    /** 解析一个来源：合集走本地实时列目录，否则交给饭太硬原生，再做子目录筛选。 */
    String[] sourceDetail(J src) {
        if (src == null || src.str("pwd_id").isEmpty()) return null;
        String[] mine = ownDetail(src);
        if (mine != null) return mine;
        // 已经定位到二级目录但目录为空/列取失败时，不能回退到上游解析整个大分享；
        // 第二份文档存在空的二级目录，上游会把整包列一遍，Newbox 会卡住。
        if (isResolvedCollection(src)) return null;
        String share = src.str("share_url");
        if (share.isEmpty()) share = "https://pan.quark.cn/s/" + src.str("pwd_id");
        String[] theirs = realDetail2(share, src.str("name"));
        if (theirs == null) return null;
        return subfolder(src, theirs);
    }

    /**
     * 合并多个来源的线路：每个来源的「夸父原 / 夸父智」加上来源序号。
     * 输出按来源顺序排列：夸父原1、夸父智1、夸父原2、夸父智2；
     * 失败源用 null 占位，序号仍按来源位置计算，方便在页面上分辨是哪一份文档。
     */
    String[] combineSourceLines(List<String[]> results) {
        List<String> labels = new ArrayList<String>(), plays = new ArrayList<String>();
        if (results != null) {
            for (int i = 0; i < results.size(); i++) {
                String[] t = results.get(i);
                if (t == null || t.length < 2) continue;
                String[] flags = t[0].split("\\$\\$\\$", -1);
                String[] urls = t[1].split("\\$\\$\\$", -1);
                int n = Math.min(flags.length, urls.length);
                for (int k = 0; k < n; k++) {
                    String url = urls[k];
                    if (url.isEmpty()) continue;
                    labels.add(flags[k] + (i + 1));
                    plays.add(url);
                }
            }
        }
        if (labels.isEmpty()) return null;
        return new String[]{joinLines(labels, "$$$"), joinLines(plays, "$$$")};
    }

    private static String joinLines(List<String> parts, String sep) {
        StringBuilder sb = new StringBuilder();
        for (String part : parts) {
            if (sb.length() > 0) sb.append(sep);
            sb.append(part);
        }
        return sb.toString();
    }

    /** 拼详情 JSON：我们的静态数据（Bangumi 补全）优先，缺的字段向饭太硬那条详情借 */
    String detailJson(J item, String id, String[] theirs) {
        {
            String year = pick(item.str("vod_year"), "vod_year");
            String area = pick(item.str("vod_area"), "vod_area");
            String director = pick(item.str("vod_director"), "vod_director");
            String actor = pick(item.str("vod_actor"), "vod_actor");
            String remarks = pick(item.str("vod_remarks"), "vod_remarks");
            if (remarks.isEmpty()) remarks = item.str("resolution") + " · " + item.str("drive_name");
            String typeName = pick(item.str("group"), "type_name");
            String play = sortPlayUrls(theirs[1]);
            return "{\"list\":[{\"vod_id\":\"4k:" + Json.esc(id) + "\""
                    + ",\"vod_name\":" + J.q(item.str("name"))
                    + ",\"vod_pic\":" + J.q(item.str("vod_pic"))
                    + ",\"vod_year\":" + J.q(year)
                    + ",\"vod_area\":" + J.q(area)
                    + ",\"vod_director\":" + J.q(director)
                    + ",\"vod_actor\":" + J.q(actor)
                    + ",\"vod_remarks\":" + J.q(remarks)
                    + ",\"type_name\":" + J.q(typeName)
                    + ",\"vod_content\":" + J.q(content(item, theirs[0].replace("$$$", "/")))
                    + ",\"vod_play_from\":" + J.q(theirs[0])
                    + ",\"vod_play_url\":" + J.q(play)
                    + "}]}";
        }
    }

    /**
     * 剧集按“自然顺序”排好：夸克分享接口经常按新→旧返回，客户端会把第 12 集
     * 排在最前面。这里按集名里的数字升序整理（支持 第1集 / 01 / S01E02 / Part 2）。
     * 多条线路用 $$$ 分隔，每条线路内用 # 分隔，分别排序。
     */
    String sortPlayUrls(String play) {
        if (play == null || play.isEmpty()) return play;
        String[] lines = play.split("\\$\\$\\$", -1);
        StringBuilder all = new StringBuilder();
        for (int li = 0; li < lines.length; li++) {
            if (li > 0) all.append("$$$");
            String[] parts = lines[li].split("#", -1);
            // 同一线路里如果来自多个子目录（不同季/不同画质），先按目录分组，
            // 每组内再排序；不能把不同目录结构的集数混在一起排序。
            java.util.LinkedHashMap<String, List<String>> groups =
                    new java.util.LinkedHashMap<String, List<String>>();
            for (String part : parts) {
                if (part.isEmpty()) continue;
                String key = episodeDirectoryKey(part);
                List<String> group = groups.get(key);
                if (group == null) {
                    group = new ArrayList<String>();
                    groups.put(key, group);
                }
                group.add(part);
            }
            boolean first = true;
            for (List<String> eps : groups.values()) {
                java.util.Collections.sort(eps, new java.util.Comparator<String>() {
                    public int compare(String a, String b) {
                        return compareEpisodes(a, b);
                    }
                });
                for (String ep : eps) {
                    if (!first) all.append('#');
                    all.append(ep);
                    first = false;
                }
            }
        }
        return all.toString();
    }

    private static String playLabel(String entry) {
        int p = entry.indexOf('$');
        return p < 0 ? entry : entry.substring(0, p);
    }

    /** 自有剧集 id 形如 4k:own:<pwd>:<上级目录 fid>:<文件 fid>；按上级目录分组。 */
    private static String episodeDirectoryKey(String entry) {
        int cut = entry.lastIndexOf('$');
        if (cut < 0) return "";
        String id = entry.substring(cut + 1);
        if (!id.startsWith("4k:own:")) return "";
        String spec = id.substring("4k:own:".length());
        String[] seg = spec.split(":", -1);
        if (seg.length >= 4) return seg[0] + ":" + seg[3];          // 目录结构组 fid
        if (seg.length >= 2) return seg[0] + ":" + seg[1];          // 老格式：上级目录 fid
        return "";
    }

    /* 文件名常以 [1.02GB] 开头，直接自然排序会比文件大小而不是集数；
     * 先抓季号和集号，抓不到才退回自然排序。 */
    private static final Pattern EP_COMBINED = Pattern.compile(
            "(?i)(?<![A-Za-z0-9])S(\\d{1,2})[ ._-]*E(?:P)?(\\d{1,3})(?!\\d)");
    private static final Pattern SEASON_WORD = Pattern.compile(
            "(?i)(?<![A-Za-z0-9])(?:Season|S)[ ._-]*(\\d{1,2})(?!\\d)");
    private static final Pattern SEASON_CN = Pattern.compile("第\\s*(\\d{1,2})\\s*季");
    private static final Pattern SEASON_PREFIX = Pattern.compile("^\\s*(\\d{1,2})[.、．]\\s*");
    private static final Pattern EP_CN = Pattern.compile("第\\s*(\\d{1,3})\\s*[集话話]");
    private static final Pattern EP_WORD = Pattern.compile(
            "(?i)(?<![A-Za-z0-9])(?:Episode|EP)[ ._-]*(\\d{1,3})(?!\\d)");
    private static final Pattern EP_DASH = Pattern.compile(
            "(?:^|\\s)[-—]\\s*(\\d{1,3})(?=\\s|\\[|\\(|\\.|_|$)");
    private static final Pattern EP_BRACKET = Pattern.compile("\\[(\\d{1,3})\\]");
    private static final Pattern EP_PART = Pattern.compile(
            "(?i)\\bPart[ ._-]*(\\d{1,3})(?!\\d)");
    private static final Pattern SIZE_TAG = Pattern.compile(
            "(?i)^\\s*\\d+(?:\\.\\d+)?\\s*(?:GB|MB|KB|B)\\s*$");

    static class EpKey {
        int season = 0;
        int episode = 0;
        int part = 0;
        boolean hasSeason = false;
        boolean hasEpisode = false;
    }

    private static String stripLeadingTags(String s) {
        s = s == null ? "" : s.trim();
        while (s.startsWith("[")) {
            int close = s.indexOf(']');
            if (close < 0) break;
            s = s.substring(close + 1).trim();
        }
        return s;
    }

    private static int findInt(Pattern p, String s, int group) {
        Matcher m = p.matcher(s);
        if (m.find()) {
            try { return Integer.parseInt(m.group(group)); } catch (Throwable ignore) { return -1; }
        }
        return -1;
    }

    private static int lastBracketEpisode(String s) {
        Matcher m = EP_BRACKET.matcher(s);
        int last = -1;
        while (m.find()) {
            try { last = Integer.parseInt(m.group(1)); } catch (Throwable ignore) { }
        }
        return last;
    }

    private static EpKey episodeKey(String label) {
        EpKey k = new EpKey();
        Matcher m = EP_COMBINED.matcher(label);
        if (m.find()) {
            k.season = Integer.parseInt(m.group(1));
            k.episode = Integer.parseInt(m.group(2));
            k.hasSeason = true;
            k.hasEpisode = true;
        } else {
            int season = findInt(SEASON_WORD, label, 1);
            if (season < 0) season = findInt(SEASON_CN, label, 1);
            if (season < 0) {
                Matcher sm = SEASON_PREFIX.matcher(stripLeadingTags(label));
                if (sm.find()) {
                    try { season = Integer.parseInt(sm.group(1)); } catch (Throwable ignore) { }
                }
            }
            if (season >= 0) { k.season = season; k.hasSeason = true; }

            int ep = lastBracketEpisode(label);
            if (ep < 0) ep = findInt(EP_CN, label, 1);
            if (ep < 0) ep = findInt(EP_WORD, label, 1);
            if (ep < 0) ep = findInt(EP_DASH, label, 1);
            if (ep >= 0) { k.episode = ep; k.hasEpisode = true; }
        }
        int part = findInt(EP_PART, label, 1);
        if (part >= 0) {
            k.part = part;
            if (!k.hasEpisode) { k.episode = part; k.hasEpisode = true; }
        }
        return k;
    }

    private static String cleanSortLabel(String s) {
        s = s == null ? "" : s.trim();
        while (s.startsWith("[")) {
            int close = s.indexOf(']');
            if (close < 0) break;
            if (!SIZE_TAG.matcher(s.substring(1, close)).matches()) break;
            s = s.substring(close + 1).trim();
        }
        return s;
    }

    private static int compareEpisodes(String a, String b) {
        String la = playLabel(a), lb = playLabel(b);
        EpKey ka = episodeKey(la), kb = episodeKey(lb);
        // 必须是全序：先按「有集号/无集号」分组，再比季、集、Part。
        // 之前无集号的字体包/特典会走自然排序，和有集号的条目混在一起，
        // 会出现 A>B、B<C、A<C 这种循环，TimSort 直接抛
        // "Comparison method violates its general contract!"，整个详情打不开。
        if (ka.hasEpisode != kb.hasEpisode) return ka.hasEpisode ? 1 : -1;
        if (ka.hasEpisode) {
            if (ka.season != kb.season) return ka.season < kb.season ? -1 : 1;
            if (ka.episode != kb.episode) return ka.episode < kb.episode ? -1 : 1;
            if (ka.part != kb.part) return ka.part < kb.part ? -1 : 1;
            return naturalCompare(cleanSortLabel(la), cleanSortLabel(lb));
        }
        if (ka.hasSeason != kb.hasSeason) return ka.hasSeason ? 1 : -1;
        if (ka.hasSeason && ka.season != kb.season) {
            return ka.season < kb.season ? -1 : 1;
        }
        return naturalCompare(cleanSortLabel(la), cleanSortLabel(lb));
    }

    private static int naturalCompare(String a, String b) {
        int i = 0, j = 0, n = a.length(), m = b.length();
        while (i < n && j < m) {
            char ca = a.charAt(i), cb = b.charAt(j);
            if (Character.isDigit(ca) && Character.isDigit(cb)) {
                int i0 = i, j0 = j;
                while (i < n && Character.isDigit(a.charAt(i))) i++;
                while (j < m && Character.isDigit(b.charAt(j))) j++;
                int ia = i0, jb = j0;
                while (ia < i - 1 && a.charAt(ia) == '0') ia++;
                while (jb < j - 1 && b.charAt(jb) == '0') jb++;
                int lenA = i - ia, lenB = j - jb;
                if (lenA != lenB) return lenA < lenB ? -1 : 1;
                for (int k = 0; k < lenA; k++) {
                    char x = a.charAt(ia + k), y = b.charAt(jb + k);
                    if (x != y) return x < y ? -1 : 1;
                }
                continue;
            }
            char xa = Character.toLowerCase(ca), xb = Character.toLowerCase(cb);
            if (xa != xb) return xa < xb ? -1 : 1;
            i++;
            j++;
        }
        if (i < n) return 1;
        if (j < m) return -1;
        return 0;
    }

    /** 我们没有的详情字段，向饭太硬那条详情借（它有就用它的） */
    /* ============ 合集分享：只留本条目对应的那个目录 ============
     *
     * 「每周更新」是**一季一个大文件夹**（10 个分享装了 216 条条目），
     * 饭太硬那套会把整季的剧集全列出来 —— 链接里带 #/list/share/<fid> 也没用，
     * 它只取 /s/<pwd> 那一段（实测）。所以这里在详情里把不属于本条目的剧集筛掉。
     *
     * 数据侧（src/subfolder.py）已经在同步时把每个条目对应的**二级目录名**写进
     * item["subfolder"]，这里拿它 + 番名/别名去比每一集的标签和它 id 里的
     * parent / vodName / fileName；一个都认不出来就原样返回（宁可多列，不能点开是空的）。
     */
    String[] subfolder(J item, String[] theirs) {   // 包内可见，方便本地自检
        filterNote = "";
        if (!subfolderOnly || theirs == null || theirs.length < 2) return theirs;
        if (item.str("share_count").isEmpty() || "1".equals(item.str("share_count"))) return theirs;
        try {
            String folder = item.str("subfolder");
            List<String> probes = new ArrayList<String>();
            if (!folder.isEmpty()) probes.add(norm(folder));
            for (String piece : item.str("match_aliases").split("[、/／|]")) {
                String n = norm(piece);
                if (n.length() >= 2 && !probes.contains(n)) probes.add(n);
            }
            for (String piece : item.str("vod_alias").split("[、/／|]")) {
                String n = norm(piece);
                if (n.length() >= 2 && !probes.contains(n)) probes.add(n);
            }
            for (String n : aliases(item.str("name"))) {
                if (!probes.contains(n)) probes.add(n);
            }
            if (probes.isEmpty()) return theirs;

            String[] got = pickEpisodes(theirs, probes);
            if (got[2].equals("0")) {
                String sample = firstLabels(theirs[1], 2);
                filterNote = "合集子目录：没认出《" + item.str("name") + "》对应的目录，先按全部 " + got[3]
                        + " 集列出（示例：" + sample + "）";
                if (!folder.isEmpty()) filterNote += "（数据里的目录名：" + folder + "）";
                return theirs;
            }
            filterNote = "合集子目录：已只保留《" + item.str("name") + "》对应的目录"
                    + (folder.isEmpty() ? "" : "「" + folder + "」") + "（" + got[3] + " 集 -> " + got[2] + " 集）";
            return new String[]{got[0], got[1]};
        } catch (Throwable t) {
            filterNote = "合集子目录：筛选出错(" + t + ")，按全部集数列出";
            return theirs;
        }
    }

    /**
     * 合集条目：用本地清单直接出剧集（不调用它解析整季）
     *
     * 返回 {线路名, 播放列表}；不是合集 / 没有清单 / 清单里没这一部 -> null（回退老路）
     */
    /**
     * 合集条目：**自己从二级目录开始实时列目录**（不叫它解析整个大包，也不依赖预列清单）
     *
     * 目录是匿名的（令牌 + 列目录都不需要登录），所以我们只列「本条目那一层」：
     *   * 那一层有正片 -> 直接出剧集（大多数番就是这一层，1 个请求）
     *   * 那一层还是合集（里面套着分季/Part）-> 再列它的子目录（最多 30 个、深度 2），
     *     把这些子目录里的正片一起列出来（同一系列放一起）
     * 取流仍然交给它那套（见 playerContent 的 4k:own 分支），登录/转存/直链都是它的。
     */
    private static final java.util.HashMap<String, Object[]> epsCache =
            new java.util.HashMap<String, Object[]>();     // 详情（剧集列表）缓存：pwd|fid|番名 -> [时间, 结果]

    private static final Pattern SPECIAL_DIR = Pattern.compile(
            "(?i)(^|[^a-z])(sps?|ova|oads?|ncop|nced|menu|pv|cm|trailer|shorts?|specials?|bonus|extras?|fonts?|subs?)([^a-z]|$)"
            + "|特典|番外|特别|特別|花絮|预告|預告|字幕|小剧场|小劇場");

    private static boolean isSpecialDirectory(String name) {
        return SPECIAL_DIR.matcher(name == null ? "" : name).find();
    }

    /** 夸克列目录返回 size（字节）；按播放器习惯显示 [69.43MB]。 */
    static String fileSizeTag(String raw) {
        long n;
        try {
            n = Long.parseLong(String.valueOf(raw == null ? "" : raw).trim());
        } catch (Throwable ignore) {
            return "";
        }
        if (n <= 0) return "";
        double v;
        String unit;
        if (n >= 1024L * 1024L * 1024L) {
            v = n / 1073741824.0; unit = "GB";
        } else if (n >= 1024L * 1024L) {
            v = n / 1048576.0; unit = "MB";
        } else if (n >= 1024L) {
            v = n / 1024.0; unit = "KB";
        } else {
            return "[" + n + "B]";
        }
        return "[" + String.format(java.util.Locale.US, "%.2f", v) + unit + "]";
    }

    String[] ownDetail(J item) {
        try {
            if (!ownPlay) return null;
            String pwd = item.str("pwd_id");
            long count = 1;
            try { count = Long.parseLong(item.str("share_count")); } catch (Throwable ignore) { }
            if (pwd.isEmpty() || count <= 1) return null;              // 不是合集
            String fid = item.str("subfolder_fid");
            String folder = item.str("subfolder");
            long now = System.currentTimeMillis();
            String cacheKey = pwd + "|" + fid + "|" + item.str("name");
            Object[] cached = epsCache.get(cacheKey);
            if (cached != null && now - (Long) cached[0] < 600000) {
                return (String[]) cached[1];            // 10 分钟内再打开：秒开，不再列目录
            }
            String stoken = stokenOf(pwd);
            if (stoken.isEmpty()) return null;

            // 没有 fid（老数据）时：先列分享根，按名字找到那一层
            if (fid.isEmpty() && !folder.isEmpty()) {
                String want = norm(folder);
                for (J f : listFolder(pwd, stoken, "0")) {
                    if (f.str("dir").equals("true") && norm(f.str("file_name")).equals(want)) {
                        fid = f.str("fid");
                        break;
                    }
                }
            }
            if (fid.isEmpty()) return null;

            List<String> eps = new ArrayList<String>();
            String base = norm(folder);
            collectEpisodes(pwd, stoken, fid, folder, base, fid, 0, 0, eps);
            if (eps.isEmpty()) return null;

            StringBuilder url = new StringBuilder();
            for (int k = 0; k < eps.size(); k++) {
                if (k > 0) url.append("#");
                url.append(eps.get(k));
            }
            filterNote = "实时列目录：《" + item.str("name") + "》共 " + eps.size() + " 集";
            String list = url.toString();
            String[] got = new String[]{"夸父原$$$夸父智", list + "$$$" + list};
            epsCache.put(cacheKey, new Object[]{now, got});
            return got;
        } catch (Throwable t) {
            return null;                     // 出问题就回退「它自己解析 + 按目录筛」
        }
    }

    /**
     * 递归收集某个目录（含其子目录）里的正片，拼成
     * `名字$4k:own:<pwd>:<上级目录 fid>:<文件 fid>:<目录结构组 fid>`。
     *
     * 不按季数隐藏任何目录；同一目录层级下的分季/画质子目录各成一个目录结构组，
     * SPs/OVA/特典子目录并入所属季/画质组。排序时按组分组、组内排序，不跨目录结构混排。
     */
    private void collectEpisodes(String pwd, String stoken, String fid, String dirName, String base,
                                 String groupFid, int depth, int idx, List<String> out) {
        if (depth > 2 || out.size() > 500) return;
        List<J> rows;
        try {
            rows = listFolder(pwd, stoken, fid);
        } catch (Throwable t) {
            return;
        }
        List<String> allSubDirs = new ArrayList<String>();
        int structuralCount = 0;
        String onlyStructuralFid = "";
        for (J f : rows) {
            if (!f.str("dir").equals("true")) continue;
            String name = f.str("file_name");
            if (allSubDirs.size() < 30) {
                allSubDirs.add(f.str("fid") + "\u0001" + name);
                if (!isSpecialDirectory(name)) {
                    structuralCount++;
                    onlyStructuralFid = f.str("fid");
                }
            }
        }
        for (J f : rows) {
            if (f.str("dir").equals("true")) continue;
            String name = f.str("file_name");
            String low = name.toLowerCase();
            if (!(low.endsWith(".mp4") || low.endsWith(".mkv") || low.endsWith(".ts")
                    || low.endsWith(".m2ts") || low.endsWith(".avi") || low.endsWith(".mov")
                    || low.endsWith(".webm") || low.endsWith(".rmvb") || low.endsWith(".flv")
                    || low.endsWith(".wmv") || low.endsWith(".zip") || low.endsWith(".rar")
                    || low.endsWith(".7z"))) {
                continue;                     // 字幕之类不列
            }
            String label = name;
            if (low.endsWith(".zip") || low.endsWith(".rar") || low.endsWith(".7z")) {
                label = name + "（压缩包，需下载解压）";
            }
            if (!norm(dirName).equals(base)) label = dirName + " " + label;   // 分季的加前缀
            String sizeTag = fileSizeTag(f.str("size"));
            if (!sizeTag.isEmpty()) label = sizeTag + " " + label;
            out.add(label + "$4k:own:" + pwd + ":" + fid + ":" + f.str("fid") + ":" + groupFid);
        }
        for (String sub : allSubDirs) {
            String[] parts = sub.split("\u0001", 2);
            String name = parts.length > 1 ? parts[1] : "";
            String childGroup = parts[0];
            if (isSpecialDirectory(name)) {
                // SPs 等特典如果所在层只有一个季/画质目录，就并入它；否则跟父目录组。
                childGroup = structuralCount == 1 ? onlyStructuralFid : groupFid;
            }
            collectEpisodes(pwd, stoken, parts[0], name, base,
                    childGroup, depth + 1, idx, out);
        }
    }

    /** 列一个目录（翻页，最多 3 页）；匿名，只要令牌和 pwd */
    List<J> listFolder(String pwd, String stoken, String fid) throws Exception {
        List<J> out = new ArrayList<J>();
        for (int page = 1; page <= 3; page++) {
            String url = "https://drive-h.quark.cn/1/clouddrive/share/sharepage/detail"
                    + "?pr=ucpro&fr=pc&pwd_id=" + enc(pwd) + "&stoken=" + enc(stoken)
                    + "&pdir_fid=" + enc(fid) + "&force=0&_page=" + page
                    + "&_size=200&__dt=1&__t=" + System.currentTimeMillis();
            J data = J.parse(http("GET", url, null, null, "https://pan.quark.cn/")).node("data");
            if (data == null) break;
            List<J> rows = data.arr("list");
            out.addAll(rows);
            if (rows.size() < 200) break;
        }
        return out;
    }

    /** 分享令牌（匿名申请；内存缓存 10 分钟，一个包只申请一次） */
    private static String stPwd = null;
    private static String stValue = null;
    private static long stAt = 0;

    String stokenOf(String pwd) {
        long now = System.currentTimeMillis();
        if (pwd.equals(stPwd) && stValue != null && now - stAt < 600000) return stValue;
        String got = newToken(pwd);
        if (!got.isEmpty()) {
            stPwd = pwd;
            stValue = got;
            stAt = now;
        }
        return got;
    }

    /** 申请一只新的分享令牌（只在旧 stoken 列不动时才用） */
    private String newToken(String pwd) {
        try {
            String body = "{\"pwd_id\":" + J.q(pwd) + ",\"passcode\":\"\"}";
            String tkJson = http("POST", "https://drive-h.quark.cn/1/clouddrive/share/sharepage/token",
                    body, null, "https://pan.quark.cn/");
            J data = J.parse(tkJson).node("data");
            return data == null ? "" : data.str("stoken");
        } catch (Throwable t) {
            return "";
        }
    }

    /**
     * 参考模板：让**它自己**去解析一个**单部分享**（最小、不会 OOM），
     * 从它的播放 id 里拆出真实 tX 结构当模板 —— 我们猜不准的字段（flag / shareUser…）
     * 就照它对的值来。只跑一次，之后缓存。
     */
    J reference() {
        if (refTx != null) return refTx;
        if (refTried) return null;
        refTried = true;
        try {
            for (J it : data().arr("items")) {
                long count = 1;
                try { count = Long.parseLong(it.str("share_count")); } catch (Throwable ignore) { }
                if (count != 1 || it.str("pwd_id").isEmpty()) continue;   // 单部分享最小
                String[] t = realDetail2("https://pan.quark.cn/s/" + it.str("pwd_id"), it.str("name"));
                if (t == null) continue;
                String json = null;
                for (String group : t[1].split("\\$\\$\\$")) {
                    for (String ep : group.split("#")) {
                        int cut = ep.lastIndexOf('$');
                        if (cut > 0 && ep.charAt(cut + 1) == '{') { json = ep.substring(cut + 1); break; }
                    }
                    if (json != null) break;
                }
                if (json == null) continue;
                refTx = J.parse(json);
                refSample = briefly(json);
                return refTx;
            }
        } catch (Throwable ignore) { }
        return null;
    }

    /** 把一条文件拼成它自己的 tX JSON：以参考模板为底，覆盖成本条 + 本分享的值 */
    String txJson(String pwd, String stoken, J f, String flag) {
        J ref = reference();
        StringBuilder sb = new StringBuilder("{");
        List<String> done = new ArrayList<String>();
        if (ref != null) {
            for (String k : ref.keys()) {            // 模板里有、我们不覆盖的字段照抄
                if (isOurs(k)) continue;
                comma(sb);
                sb.append(J.q(k)).append(":").append(J.q(ref.str(k)));
                done.add(k);
            }
        }
        put(sb, done, "fid", f.str("fid"));
        put(sb, done, "share_fid_token", f.str("tk"));
        put(sb, done, "file_name", f.str("n"));
        putNum(sb, done, "size", f.str("s"));
        put(sb, done, "pdir_fid", f.str("p"));
        put(sb, done, "format_type", f.str("t"));
        putNum(sb, done, "l_created_at", f.str("c"));
        put(sb, done, "sId", pwd);
        put(sb, done, "sToken", stoken);
        put(sb, done, "pg", ref != null && !ref.str("pg").isEmpty() ? ref.str("pg") : "1");
        put(sb, done, "parent", f.str("d"));
        put(sb, done, "vodName", f.str("d"));
        put(sb, done, "sub", f.str("d"));
        if (ref == null || ref.str("flag").isEmpty()) put(sb, done, "flag", flag);
        return sb.append("}").toString();
    }

    /** 把夸克列目录的一行，转成清单里那种短字段（fid/n/s/tk/p/t/c/d） */
    private J asFile(J raw, String dirName) {
        return J.parse("{\"fid\":" + J.q(raw.str("fid"))
                + ",\"n\":" + J.q(raw.str("file_name"))
                + ",\"s\":" + (raw.str("size").isEmpty() ? "0" : raw.str("size"))
                + ",\"tk\":" + J.q(raw.str("share_fid_token"))
                + ",\"p\":" + J.q(raw.str("pdir_fid"))
                + ",\"t\":" + J.q(raw.str("format_type"))
                + ",\"c\":" + (raw.str("created_at").isEmpty() ? "0" : raw.str("created_at"))
                + ",\"d\":" + J.q(dirName) + "}");
    }

    private static boolean isOurs(String k) {
        // 注意：flag / shareUser 不在这里 —— 它们要照它自己那份（模板）来，
        // 我们猜的值（线路名/昵称）它可能不认，这是「多台设备都播不了」的嫌疑之一。
        return "fid".equals(k) || "share_fid_token".equals(k) || "file_name".equals(k)
                || "size".equals(k) || "pdir_fid".equals(k) || "format_type".equals(k)
                || "l_created_at".equals(k) || "sId".equals(k) || "sToken".equals(k)
                || "pg".equals(k) || "parent".equals(k)
                || "vodName".equals(k) || "sub".equals(k);
    }

    private static void comma(StringBuilder sb) {
        if (sb.length() > 1) sb.append(",");
    }

    private static void put(StringBuilder sb, List<String> done, String k, String v) {
        if (done.contains(k)) return;
        comma(sb);
        sb.append(J.q(k)).append(":").append(J.q(v == null ? "" : v));
        done.add(k);
    }

    private static void putNum(StringBuilder sb, List<String> done, String k, String v) {
        if (done.contains(k)) return;
        comma(sb);
        sb.append(J.q(k)).append(":").append(v == null || v.isEmpty() ? "0" : v);
        done.add(k);
    }

    /**
     * 转发取流：先清掉它内部缓存的「上次的线路/登录状态」（它有 setFlag 就是干这个的）。
     *
     * 不清的话：同一部番过一段时间再点，它会拿缓存里的旧状态去取，返回的直链已经失效
     * （表现就是「获取到无效链接」）。
     */
    /** 详情页线路名带来源序号，转发给饭太硬前要还原成它认的“夸父原/夸父智”。 */
    static String baseFlag(String flag) {
        if (flag == null) return "";
        if (flag.contains("夸父原")) return "夸父原";
        if (flag.contains("夸父智")) return "夸父智";
        return flag;
    }

    private String forward(Spider rq, String flag, String id, List<String> vipFlags) {
        try {
            rq.getClass().getMethod("setFlag", String.class).invoke(rq, "");
        } catch (Throwable ignore) { }
        return rq.playerContent(baseFlag(flag), id, vipFlags);
    }

    private static String briefly(String s) {
        if (s == null) return "(null)";
        return s.length() > 300 ? s.substring(0, 300) + "…" : s;
    }

    /** 按一组关键词筛剧集：返回 {线路名, 播放列表, 留下的集数, 总集数} */
    String[] pickEpisodes(String[] theirs, List<String> probes) {
        String[] flags = theirs[0].split("\\$\\$\\$");
        String[] groups = theirs[1].split("\\$\\$\\$");
        StringBuilder outFlags = new StringBuilder(), outUrls = new StringBuilder();
        int total = 0, kept = 0;
        for (int g = 0; g < groups.length; g++) {
            String flag = g < flags.length ? flags[g] : "";
            boolean wholeGroup = matches(flag, probes, false);
            StringBuilder eps = new StringBuilder();
            int inGroup = 0;
            for (String ep : groups[g].split("#")) {
                if (ep.isEmpty()) continue;
                total++;
                if (wholeGroup || episodeMatches(ep, probes)) {
                    if (inGroup++ > 0) eps.append("#");
                    eps.append(ep);
                    kept++;
                }
            }
            if (inGroup > 0) {
                if (outUrls.length() > 0) { outFlags.append("$$$"); outUrls.append("$$$"); }
                outFlags.append(flag);
                outUrls.append(eps);
            }
        }
        return new String[]{outFlags.toString(), outUrls.toString(), String.valueOf(kept), String.valueOf(total)};
    }

    /** 番名的几种写法：名字里的「A/B」拆开当别名，另外带上数据里的别名（Bangumi 的） */
    List<String> aliases(String name) {
        List<String> out = new ArrayList<String>();
        for (String piece : name.split("[/／|]")) {
            String norm = norm(piece);
            if (norm.length() >= 2 && !out.contains(norm)) out.add(norm);
        }
        String whole = norm(name);
        if (whole.length() >= 2 && !out.contains(whole)) out.add(0, whole);
        return out;
    }

    /** 这一集是不是属于本条目：标签 + id JSON 里的 parent/vodName/file_name 都比一遍 */
    boolean episodeMatches(String ep, List<String> probes) {
        int cut = ep.lastIndexOf('$');
        String label = cut > 0 ? ep.substring(0, cut) : ep;
        if (matches(label, probes, true)) return true;
        if (cut > 0 && ep.charAt(cut + 1) == '{') {
            try {
                J meta = J.parse(ep.substring(cut + 1));
                if (matches(meta.str("parent"), probes, false)) return true;
                if (matches(meta.str("vodName"), probes, false)) return true;
                if (matches(meta.str("file_name"), probes, false)) return true;
            } catch (Throwable ignore) { }
        }
        return false;
    }

    /** 认目录：整名包含优先；标签再宽松一点（前 8 个字） */
    boolean matches(String text, List<String> probes, boolean loose) {
        String hay = norm(text);
        if (hay.isEmpty()) return false;
        for (String a : probes) {
            if (hay.contains(a) || (a.contains(hay) && hay.length() >= 2)) return true;
            if (loose && a.length() >= 8 && hay.contains(a.substring(0, 8))) return true;
        }
        return false;
    }

    /** 认不出来时把前几集标签写进简介，方便排查 */
    String firstLabels(String urls, int n) {
        StringBuilder sb = new StringBuilder();
        for (String group : urls.split("\\$\\$\\$")) {
            for (String ep : group.split("#")) {
                if (ep.isEmpty()) continue;
                int cut = ep.lastIndexOf('$');
                String label = cut > 0 ? ep.substring(0, cut) : ep;
                if (sb.length() > 0) sb.append(" / ");
                sb.append(label.length() > 36 ? label.substring(0, 36) : label);
                if (--n <= 0) return sb.toString();
            }
        }
        return sb.toString();
    }

    /** 番名归一化：剥括号、剥「147.」序号、剥 S2/第2期、去标点空格，转小写 */
    static String norm(String s) {
        if (s == null) return "";
        String t = s.replaceAll("[\\[\\(（【][^\\]\\)）】]*[\\]\\)）】]", "");
        t = t.replaceAll("^\\s*\\d{1,4}\\s*[.\\-_、 ]\\s*", "");
        t = t.replaceAll("(?i)(?<![a-z0-9])(s\\d{1,2}|season\\s*\\d{1,2})(?![0-9])", "");
        t = t.replaceAll("第\\s*[0-9一二三四五六七八九十]{1,3}\\s*[期季部]", "");
        t = t.replaceAll("[\\s\\-_~·・:：,，。.、!！?？/\\\\|+&]+", "");
        return t.toLowerCase();
    }

    private String pick(String mine, String key) {
        if (mine != null && !mine.isEmpty()) return mine;
        if (theirsMeta == null) return "";
        return theirsMeta.str(key);
    }

    /** 简介：我们的 Bangumi 简介 + 画质/修复/解析备注（有分享链接也附上） */
    private String content(J item, String parseFrom) {
        StringBuilder sb = new StringBuilder();
        String mine = item.str("vod_content");
        if (!mine.isEmpty()) {
            sb.append(mine).append("\n\n");
        } else if (theirsMeta != null) {
            String other = theirsMeta.str("vod_content");
            if (!other.isEmpty()) sb.append(other).append("\n\n");
        }
        if (!lastPlayNote.isEmpty()) sb.append(lastPlayNote).append("\n");
        if (!filterNote.isEmpty()) sb.append(filterNote).append("\n");
        sb.append("画质 ").append(item.str("resolution"))
          .append(" ｜ 修复 ").append(item.str("model"))
          .append(" ｜ 解析：饭太硬原生(").append(parseFrom).append(")");
        String share = item.str("share_url");
        if (!share.isEmpty()) sb.append("\n分享链接：").append(share);
        return sb.toString();
    }

    /** 返回单条条目，把原因写进简介（失败时也能在 App 里看到原因） */
    private String oneItem(J item, String id, String from, String play, String content) {
        return "{\"list\":[{\"vod_id\":\"4k:" + Json.esc(id) + "\""
                + ",\"vod_name\":" + J.q("⚠️ " + item.str("name"))
                + ",\"vod_pic\":" + J.q(item.str("vod_pic"))
                + ",\"vod_year\":" + J.q(item.str("vod_year"))
                + ",\"vod_area\":" + J.q(item.str("vod_area"))
                + ",\"vod_content\":" + J.q(content)
                + ",\"vod_play_from\":" + J.q(from)
                + ",\"vod_play_url\":" + J.q(play)
                + "}]}";
    }

    @Override
    public String playerContent(String flag, String id, List<String> vipFlags) {
        if (id != null && id.startsWith("4k:own:")) {
            try {
                String spec = id.substring("4k:own:".length());
                String[] seg = spec.split(":", -1);
                String pwd, pdirFid, fid;
                if (seg.length >= 3) {
                    pwd = seg[0]; pdirFid = seg[1]; fid = seg[2];   // 新格式多一个目录结构组 fid
                } else {
                    int c1 = spec.indexOf(':'), c2 = spec.lastIndexOf(':');
                    pwd = spec.substring(0, c1);
                    pdirFid = spec.substring(c1 + 1, c2);
                    fid = spec.substring(c2 + 1);
                }
                String stoken = stokenOf(pwd);
                if (stoken.isEmpty()) return media("拿不到分享令牌（分享可能被删/改了）");
                // 列一次这个文件所在的目录：既确认文件还在，也顺便拿到**当前的** share_fid_token
                J file = null;
                for (J f : listFolder(pwd, stoken, pdirFid)) {
                    if (f.str("fid").equals(fid)) { file = f; break; }
                }
                if (file == null) return media("分享里找不到这个文件（分享被改了？）");
                String playFlag = baseFlag(flag);
                String tx = txJson(pwd, stoken, asFile(file, ""), playFlag);
                Spider rq = real();
                if (rq == null) return media("拿不到饭太硬的夸克实现：" + realReason);
                String out = rq.playerContent(playFlag, tx, vipFlags);   // 它去转存 + 取直链
                if (out == null || out.length() < 20 || !out.contains("url")) {
                    lastPlayNote = "上次取流失败：" + briefly(out) + " ｜ 我们发过去的： " + briefly(tx);
                    return media("取流没返回地址。它返回：" + briefly(out)
                            + " ｜ 我们发过去的：" + briefly(tx) + " ｜ 它的模板：" + briefly(refSample));
                }
                return out;
            } catch (Throwable t) {
                return media("取流失败：" + t);
            }
        }
        if (id != null && id.startsWith("4k:diag")) {
            return media("这是诊断线路：请回到该条目的简介看失败原因（详情页上方文字）");
        }
        Spider rq = real();
        if (rq == null) return media("拿不到饭太硬的夸克实现：" + realReason);
        try {
            return forward(rq, flag, id, vipFlags);        // 原样转发，含 夸父原/夸父智 的分档逻辑
        } catch (Throwable t) {
            return media("取流失败：" + t.getMessage());
        }
    }

    private String fail(String msg) {
        return "{\"list\":[],\"msg\":" + J.q(msg) + "}";
    }

    static String lastPlayNote = "";     // 上一次取流失败的原因（写到下一次详情简介里）

    private String media(String msg) {
        return "{\"parse\":0,\"playUrl\":\"\",\"url\":\"\",\"msg\":" + J.q(msg) + "}";
    }

    /* ===== 直接调用饭太硬 jar 里的夸克实现（解密 dex，只能经 Init.loader() 拿） ===== */

    private Spider build(String ext) {
        try {
            ClassLoader cl = Init.loader();
            if (cl == null) { realReason = "Init.loader() 返回空"; return null; }
            Class<?> c = cl.loadClass("com.github.catvod.spider.Cloud_quark");
            Spider s = (Spider) c.newInstance();
            s.init(appContext, ext);
            return s;
        } catch (Throwable t) {
            realReason = "加载 Cloud_quark 失败：" + t;
            return null;
        }
    }

    private String[] detailOf(Spider rq, String share, String name) {
        if (rq == null) return null;
        try {
            // 第一条路：它的 detailContent（内部剧名传空）
            String json = rq.detailContent(java.util.Arrays.asList(share));
            String[] got = parsePlayList(json);
            if (got != null) return got;
            realReason = "detailContent 没出播放列表";

            // 第二条路：detailVideo(list, 剧名) + Tq.v(ef)（反射；和玩偶 Pan.panList 同一条路）
            Object ef = rq.getClass()
                    .getMethod("detailVideo", List.class, String.class)
                    .invoke(rq, java.util.Arrays.asList(share), name == null ? "" : name);
            if (ef == null) { realReason += "；detailVideo 返回空（多为未扫码登录）"; return null; }
            ClassLoader cl = Init.loader();
            Class<?> tq = cl.loadClass("com.github.catvod.spider.merge.Tq");
            String json2 = (String) tq.getMethod("v", ef.getClass()).invoke(null, ef);
            got = parsePlayList(json2);
            if (got != null) return got;
            realReason += "；detailVideo+Tq.v 也没出播放列表";
            return null;
        } catch (Throwable t) {
            realReason = "调用它的详情抛异常：" + t;
            return null;
        }
    }

    /** 从它的详情 JSON 里取 {vod_play_from, vod_play_url} */
    private String[] parsePlayList(String json) {
        try {
            if (json == null || json.length() < 20) return null;
            List<J> list = J.parse(json).arr("list");
            if (list.isEmpty()) return null;
            J first = list.get(0);
            String from = first.str("vod_play_from");
            String url = first.str("vod_play_url");
            if (from.isEmpty() || url.isEmpty()) return null;
            theirsMeta = first;          // 留一份：我们没有的详情字段可以向它借
            return new String[]{from, url};
        } catch (Throwable t) {
            return null;
        }
    }

    /**
     * 解析分享，两条路：
     *  1) `Cloud_quark.detailContent(["https://pan.quark.cn/s/<pwd>"])` —— 但它内部是
     *     `detailVideo(list, "")`，**剧名传空**；有些分享（整季合集/多层目录）靠剧名才找对目录；
     *  2) 所以失败时再走一次 `detailVideo(list, 剧名)` + `Tq.v(ef)`（反射调用，和玩偶哥哥
     *     `Pan.panList` 用的是同一个方法、同一份参数），把 Ef 转成 JSON 再取播放列表。
     * 会话优先用配置里的 ext 原样初始化（用户扫码登录的会话就在共用单例里）；
     * 拿不到才用 ext.session 补一次。
     */
    private String[] realDetail(String pwd, String name) {
        return realDetail2("https://pan.quark.cn/s/" + pwd, name);
    }

    /** 同 realDetail，但直接给完整分享链接（合集条目带 #/list/share/<fid>） */
    private String[] realDetail2(String share, String name) {
        if (!plainTried) {
            plainTried = true;
            realPlain = build(extRaw.isEmpty() ? "{}" : extRaw);
        }
        String[] r = detailOf(realPlain, share, name);
        if (r != null) { realQuark = realPlain; return r; }

        if (!sessionUrl.isEmpty() && !sessionTried) {
            sessionTried = true;
            realSession = build("{\"Cloud-drive\":" + J.q(sessionUrl) + "}");
            r = detailOf(realSession, share, name);
            if (r != null) {
                realQuark = realSession;
                realReason = "配置里没有会话，用了 ext.session";
                return r;
            }
        }
        return null;
    }

    private Spider real() {
        if (realQuark != null) return realQuark;
        if (!plainTried) {
            plainTried = true;
            realPlain = build(extRaw.isEmpty() ? "{}" : extRaw);
        }
        if (realPlain != null) { realQuark = realPlain; return realQuark; }
        if (!sessionUrl.isEmpty() && !sessionTried) {
            sessionTried = true;
            realSession = build("{\"Cloud-drive\":" + J.q(sessionUrl) + "}");
            realQuark = realSession;
        }
        return realQuark;
    }

    /* ===================== HTTP / JSON 极简实现 ===================== */

    private static String http(String method, String url, String body, String extraHeader, String referer)
            throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(25000);
        c.setRequestMethod(method);
        c.setRequestProperty("User-Agent", PC_UA);
        c.setRequestProperty("Accept", "application/json, text/plain, */*");
        c.setRequestProperty("Referer", referer == null ? "https://pan.quark.cn/" : referer);
        if (extraHeader != null) {
            for (String line : extraHeader.split("\n")) {
                int i = line.indexOf(':');
                if (i > 0) c.setRequestProperty(line.substring(0, i).trim(), line.substring(i + 1).trim());
            }
        }
        if (body != null) {
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            OutputStream os = c.getOutputStream();
            os.write(body.getBytes("UTF-8"));
            os.flush();
            os.close();
        }
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in == null) throw new Exception("HTTP " + code);
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        in.close();
        c.disconnect();
        String s = new String(bo.toByteArray(), "UTF-8");
        if (code >= 400) throw new Exception("HTTP " + code + " " + (s.length() > 160 ? s.substring(0, 160) : s));
        return s;
    }

    private static String enc(String s) throws Exception { return URLEncoder.encode(s, "UTF-8"); }

    /** 极简 JSON：够用即可（对象/数组/字符串/数字/布尔），不依赖 org.json */
    static class J {
        private final Object v;
        J(Object v) { this.v = v; }

        static J parse(String s) { P p = new P(s); p.ws(); return new J(p.val()); }

        Object get(String k) {
            if (v instanceof Map) {
                Object o = ((Map<?, ?>) v).get(k);
                return o instanceof J ? ((J) o).v : o;
            }
            return null;
        }
        J node(String k) {
            if (v instanceof Map) {
                Object o = ((Map<?, ?>) v).get(k);
                if (o instanceof J) return (J) o;
            }
            return null;
        }
        String str(String k) {
            Object o = get(k);
            if (o == null) return "";
            if (o instanceof String) return (String) o;
            return String.valueOf(o);
        }
        String raw() { return v instanceof String ? (String) v : String.valueOf(v); }

        @SuppressWarnings("unchecked")
        List<J> arr(String k) {
            Object o = get(k);
            if (o instanceof List) return (List<J>) o;
            return new ArrayList<J>();
        }
        List<J> arr() { return v instanceof List ? (List<J>) v : new ArrayList<J>(); }

        /** 对象的 key 列表（清单里的 dirs 按 fid 挂子节点要用） */
        @SuppressWarnings("unchecked")
        List<String> keys() {
            if (v instanceof Map) return new ArrayList<String>(((Map<String, J>) v).keySet());
            return new ArrayList<String>();
        }

        static String q(String s) { return s == null ? "\"\"" : "\"" + Json.esc(s) + "\""; }

        /** 递归下降解析器 */
        static class P {
            private final String s; private int i = 0;
            P(String s) { this.s = s; }
            void ws() { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; }
            Object val() {
                ws();
                if (i >= s.length()) return null;
                char c = s.charAt(i);
                if (c == '{') { i++; Map<String, J> m = new HashMap<String, J>(); ws();
                    if (i < s.length() && s.charAt(i) == '}') { i++; return m; }
                    while (i < s.length()) {
                        ws(); String k = (String) val(); ws();
                        if (i < s.length() && s.charAt(i) == ':') i++;
                        m.put(k, new J(val())); ws();
                        if (i < s.length() && s.charAt(i) == ',') { i++; continue; }
                        if (i < s.length() && s.charAt(i) == '}') { i++; break; }
                        break;
                    }
                    return m; }
                if (c == '[') { i++; List<J> l = new ArrayList<J>(); ws();
                    if (i < s.length() && s.charAt(i) == ']') { i++; return l; }
                    while (i < s.length()) {
                        l.add(new J(val())); ws();
                        if (i < s.length() && s.charAt(i) == ',') { i++; continue; }
                        if (i < s.length() && s.charAt(i) == ']') { i++; break; }
                        break;
                    }
                    return l; }
                if (c == '"') { i++; StringBuilder sb = new StringBuilder();
                    while (i < s.length()) { char ch = s.charAt(i++);
                        if (ch == '\\' && i < s.length()) { char e = s.charAt(i++);
                            if (e == 'n') sb.append('\n'); else if (e == 't') sb.append('\t');
                            else if (e == 'r') sb.append('\r'); else if (e == 'u' && i + 4 <= s.length()) {
                                sb.append((char) Integer.parseInt(s.substring(i, i + 4), 16)); i += 4;
                            } else sb.append(e);
                        } else if (ch == '"') break; else sb.append(ch); }
                    return sb.toString(); }
                int st = i;
                while (i < s.length() && ",}] \t\r\n".indexOf(s.charAt(i)) < 0) i++;
                String t = s.substring(st, i);
                if ("true".equals(t)) return Boolean.TRUE;
                if ("false".equals(t)) return Boolean.FALSE;
                if ("null".equals(t)) return null;
                return t;
            }
        }
    }

    static class Json {
        static String esc(String s) {
            if (s == null) return "";
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < s.length(); i++) {
                char c = s.charAt(i);
                switch (c) {
                    case '"': sb.append("\\\""); break;
                    case '\\': sb.append("\\\\"); break;
                    case '\n': sb.append("\\n"); break;
                    case '\r': sb.append("\\r"); break;
                    case '\t': sb.append("\\t"); break;
                    default:
                        if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                        else sb.append(c);
                }
            }
            return sb.toString();
        }
    }
}
