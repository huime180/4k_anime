package com.github.catvod.spider;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;

/**
 * 本地自检：影视仓筛选（四个大标题 + 季度/合集/分组/年代/类型/评分）。
 *
 *   cd /tmp/4kdata && python3 -m http.server 8125
 *   javac -d out $(find spider/src -name '*.java') spider/test/CheckFilters.java
 *   java -cp out com.github.catvod.spider.CheckFilters http://127.0.0.1:8125/anime.json
 */
public class CheckFilters {

    private static int failed = 0;

    private static void check(String what, boolean ok, String got) {
        System.out.println((ok ? "✅ " : "❌ ") + what + " = " + got);
        if (!ok) failed++;
    }

    private static String join(List<String> values) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < values.size(); i++) {
            if (i > 0) sb.append(" / ");
            sb.append(values.get(i));
        }
        return sb.toString();
    }

    private static List<String> filterNames(List<Anime4KGuard.J> filters) {
        List<String> names = new ArrayList<String>();
        for (Anime4KGuard.J f : filters) names.add(f.str("name"));
        return names;
    }

    private static Anime4KGuard.J findFilter(List<Anime4KGuard.J> filters, String key) {
        for (Anime4KGuard.J f : filters) {
            if (key.equals(f.str("key"))) return f;
        }
        return null;
    }

    private static boolean hasOption(Anime4KGuard.J filter, String label, String value) {
        if (filter == null) return false;
        for (Anime4KGuard.J o : filter.arr("value")) {
            if (label.equals(o.str("n")) && value.equals(o.str("v"))) return true;
        }
        return false;
    }

    private static int count(List<Anime4KGuard.J> items, String typeId, String year,
                             String genre, String score, String group) {
        int n = 0;
        for (Anime4KGuard.J it : items) {
            if (!typeId.equals(it.str("type_id_top"))) continue;
            if (year != null && !year.equals(it.str("vod_year"))) continue;
            if (genre != null) {
                boolean hit = false;
                for (String g : it.str("vod_genres").split("、")) {
                    if (genre.equals(g.trim())) { hit = true; break; }
                }
                if (!hit) continue;
            }
            if (score != null) {
                double need = Double.parseDouble(score), have = 0;
                try { have = Double.parseDouble(it.str("vod_score")); } catch (Throwable ignore) { }
                if (have < need) continue;
            }
            if (group != null) {
                if ("__empty__".equals(group)) {
                    if (!it.str("group").isEmpty()) continue;
                } else if (!group.equals(it.str("group"))) {
                    continue;
                }
            }
            n++;
        }
        return n;
    }

    public static void main(String[] args) throws Exception {
        String data = args.length > 0 ? args[0] : "http://127.0.0.1:8125/anime.json";
        Anime4KGuard s = new Anime4KGuard();
        s.init(null, "{\"data\":\"" + data + "\"}");

        Anime4KGuard.J home = Anime4KGuard.J.parse(s.homeContent(true));
        List<Anime4KGuard.J> classes = home.arr("class");
        HashMap<String, String> idByName = new HashMap<String, String>();
        List<String> classNames = new ArrayList<String>();
        for (Anime4KGuard.J c : classes) {
            idByName.put(c.str("type_name"), c.str("type_id"));
            classNames.add(c.str("type_name"));
        }
        check("顶层分类只有四个大标题", classes.size() == 4, join(classNames));
        check("没有「全部」伪分类", !idByName.containsKey("全部"), join(classNames));
        String weekly = idByName.get("每周更新");
        String completed = idByName.get("已经完结 合集");
        String tv = idByName.get("TV动画合集");
        String other = idByName.get("其余群友资源合集");
        check("四个标题齐全", weekly != null && completed != null && tv != null && other != null,
                weekly + " / " + completed + " / " + tv + " / " + other);

        Anime4KGuard.J filters = home.node("filters");
        check("首页带 filters", filters != null, filters == null ? "null" : "ok");
        if (filters != null) {
            List<Anime4KGuard.J> fw = filters.arr(weekly);
            List<Anime4KGuard.J> fc = filters.arr(completed);
            List<Anime4KGuard.J> ft = filters.arr(tv);
            List<Anime4KGuard.J> fo = filters.arr(other);
            check("每周更新筛选顺序", "季度 / 年代 / 类型 / 评分".equals(join(filterNames(fw))), join(filterNames(fw)));
            check("已经完结 合集筛选顺序", "合集 / 年代 / 类型 / 评分".equals(join(filterNames(fc))), join(filterNames(fc)));
            check("TV动画合集筛选顺序", "年代 / 类型 / 评分".equals(join(filterNames(ft))), join(filterNames(ft)));
            check("其余群友资源合集筛选顺序", "分组 / 年代 / 类型 / 评分".equals(join(filterNames(fo))), join(filterNames(fo)));

            Anime4KGuard.J wQuarter = findFilter(fw, "group");
            check("季度选项有 2026年10月", hasOption(wQuarter, "2026年10月", "2026年10月(秋季档)番剧合集"), "ok");
            check("年代选项有 2026", hasOption(findFilter(fw, "year"), "2026", "2026"), "ok");
            check("类型选项有 奇幻", hasOption(findFilter(fw, "genre"), "奇幻", "奇幻"), "ok");
            check("评分选项有 8分以上", hasOption(findFilter(fw, "score"), "8分以上", "8"), "ok");
            check("合集选项有 Type-Moon", hasOption(findFilter(fc, "group"), "Type-Moon 型月世界观动画", "Type-Moon 型月世界观动画"), "ok");
            check("分组选项有 普通资源", hasOption(findFilter(fo, "group"), "普通资源", "__empty__"), "ok");
            check("TV 没有分组筛选", findFilter(ft, "group") == null, "ok");
        }

        List<Anime4KGuard.J> items = s.data().arr("items");
        HashMap<String, String> ext = new HashMap<String, String>();
        Anime4KGuard.J all = Anime4KGuard.J.parse(s.categoryContent(weekly, "1", true, null));
        check("每周更新总数", all.str("total").equals(String.valueOf(count(items, weekly, null, null, null, null))),
                all.str("total"));

        ext.put("year", "2026");
        Anime4KGuard.J byYear = Anime4KGuard.J.parse(s.categoryContent(weekly, "1", true, ext));
        int expectYear = count(items, weekly, "2026", null, null, null);
        check("每周 + 年代 2026", byYear.str("total").equals(String.valueOf(expectYear)), byYear.str("total") + " / 期望 " + expectYear);
        boolean yearOk = true;
        for (Anime4KGuard.J it : byYear.arr("list")) if (!"2026".equals(it.str("vod_year"))) yearOk = false;
        check("年代筛选结果正确", yearOk, "ok");

        ext.clear(); ext.put("genre", "奇幻");
        Anime4KGuard.J byGenre = Anime4KGuard.J.parse(s.categoryContent(weekly, "1", true, ext));
        int expectGenre = count(items, weekly, null, "奇幻", null, null);
        check("每周 + 类型 奇幻", byGenre.str("total").equals(String.valueOf(expectGenre)), byGenre.str("total") + " / 期望 " + expectGenre);

        ext.clear(); ext.put("score", "8");
        Anime4KGuard.J byScore = Anime4KGuard.J.parse(s.categoryContent(weekly, "1", true, ext));
        int expectScore = count(items, weekly, null, null, "8", null);
        check("每周 + 评分 8分以上", byScore.str("total").equals(String.valueOf(expectScore)), byScore.str("total") + " / 期望 " + expectScore);

        ext.clear(); ext.put("year", "2026"); ext.put("genre", "奇幻"); ext.put("score", "8");
        Anime4KGuard.J combo = Anime4KGuard.J.parse(s.categoryContent(weekly, "1", true, ext));
        int expectCombo = count(items, weekly, "2026", "奇幻", "8", null);
        check("每周 + 年代/类型/评分 组合", combo.str("total").equals(String.valueOf(expectCombo)), combo.str("total") + " / 期望 " + expectCombo);

        ext.clear(); ext.put("group", "Type-Moon 型月世界观动画");
        Anime4KGuard.J completedGroup = Anime4KGuard.J.parse(s.categoryContent(completed, "1", true, ext));
        int expectCompleted = count(items, completed, null, null, null, "Type-Moon 型月世界观动画");
        check("已经完结 合集 + Type-Moon", completedGroup.str("total").equals(String.valueOf(expectCompleted)), completedGroup.str("total") + " / 期望 " + expectCompleted);

        ext.clear(); ext.put("group", "__empty__");
        Anime4KGuard.J otherNormal = Anime4KGuard.J.parse(s.categoryContent(other, "1", true, ext));
        int expectOther = count(items, other, null, null, null, "__empty__");
        check("其余群友资源合集 + 普通资源", otherNormal.str("total").equals(String.valueOf(expectOther)), otherNormal.str("total") + " / 期望 " + expectOther);

        System.out.println(failed == 0 ? "\n全部通过 ✅" : "\n有 " + failed + " 项不通过 ❌");
        System.exit(failed == 0 ? 0 : 1);
    }
}
