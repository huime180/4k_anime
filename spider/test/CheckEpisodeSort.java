package com.github.catvod.spider;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * 本地自检：剧集按季号/集号排序，不能被文件名开头的 [1.02GB] 文件大小带跑偏。
 */
public class CheckEpisodeSort {

    private static int failed = 0;

    private static void check(String what, boolean ok, String got) {
        System.out.println((ok ? "✅ " : "❌ ") + what + " = " + got);
        if (!ok) failed++;
    }

    private static String s1(String size, int ep) {
        return "[" + size + "GB] 女友成堆 S1NekomoekisatenMAIMa10p_2160p [MAI] Kanojo mo Kanojo "
                + String.format("[%02d]", ep) + "[Ma10p_2160p] [x265_flac_ass].mkv";
    }

    private static String s2(String size, int ep) {
        return "[" + size + "GB] 女友成堆 S2SakuratoMAIMa10p_2160p [MAI] Kanojo mo Kanojo S2 "
                + String.format("[%02d]", ep) + "[Ma10p_2160p] [x265_flac_ass].mkv";
    }

    private static List<String> labels(String play) {
        List<String> out = new ArrayList<String>();
        String[] lines = play.split("\\$\\$\\$", -1);
        for (String line : lines) {
            for (String part : line.split("#", -1)) {
                if (part.isEmpty()) continue;
                int p = part.indexOf('$');
                out.add(p < 0 ? part : part.substring(0, p));
            }
        }
        return out;
    }

    private static String join(List<String> list) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < list.size(); i++) {
            if (i > 0) sb.append("\n");
            sb.append(list.get(i));
        }
        return sb.toString();
    }

    private static String play(List<String> labels) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < labels.size(); i++) {
            if (i > 0) sb.append('#');
            sb.append(labels.get(i)).append("$u").append(i);
        }
        return sb.toString();
    }

    public static void main(String[] args) {
        Anime4KGuard s = new Anime4KGuard();

        // 截图里的数据：按文件大小升序排列，现在应该变成 S1 01..12 再 S2 01..
        List<String> mixed = new ArrayList<String>(Arrays.asList(
                s2("1.02", 11),
                s1("1.04", 3),
                s1("1.05", 7),
                s1("1.05", 8),
                s1("1.05", 10),
                s1("1.09", 2),
                s1("1.10", 4),
                s1("1.21", 6),
                s1("1.25", 12),
                s1("1.00", 1),
                s1("1.02", 5),
                s1("1.03", 9),
                s1("1.04", 11),
                s2("1.00", 1),
                s2("1.01", 2)
        ));
        String sorted = s.sortPlayUrls(play(mixed));
        List<String> got = labels(sorted);
        List<String> expected = new ArrayList<String>();
        for (int ep = 1; ep <= 12; ep++) expected.add(s1("?", ep));
        for (int ep = 1; ep <= 2; ep++) expected.add(s2("?", ep));
        // 上面 s1("?", ep) 只是占位，比较时只看季/集是否递增
        boolean seasonFirst = true;
        int lastSeason = 0, lastEp = 0;
        for (String label : got) {
            int season = label.contains(" S2") || label.contains("S2Sakurato") ? 2 : 1;
            int ep = gotEp(label);
            if (season < lastSeason || (season == lastSeason && ep <= lastEp)) seasonFirst = false;
            lastSeason = season;
            lastEp = ep;
        }
        check("女友成堆按季/集升序（不被文件大小影响）", seasonFirst, join(got));
        check("S1 在 S2 前", got.get(0).contains("S1"), got.get(0));

        // 伊莉雅：文件名前面用「1.」「4.」表示季号，先分季再按集
        List<String> il = new ArrayList<String>(Arrays.asList(
                illya(4, 1), illya(1, 2), illya(4, 2), illya(1, 1), illya(1, 3)));
        List<String> ig = labels(s.sortPlayUrls(play(il)));
        boolean illyaOk = true;
        int ilLastS = 0, ilLastE = 0;
        for (String label : ig) {
            int season = gotSeason(label);
            int ep = gotEp(label);
            if (season < ilLastS || (season == ilLastS && ep <= ilLastE)) illyaOk = false;
            ilLastS = season;
            ilLastE = ep;
        }
        check("伊莉雅多季按 1.→4. 分组", illyaOk && ig.get(0).contains("] 1."), join(ig));

        // Wistoria：文件名以 [MG] 开头，集号在 " - 24" 里
        List<String> w = new ArrayList<String>();
        for (int ep = 24; ep >= 13; ep--) {
            w.add("[MG] Tsue to Tsurugi no Wistoria - " + ep
                    + " [WebRip 2160p HEVC-10bit AAC SRTx2].mkv");
        }
        List<String> wg = labels(s.sortPlayUrls(play(w)));
        boolean wOk = true;
        for (int i = 0; i < wg.size(); i++) {
            if (gotEp(wg.get(i)) != i + 13) wOk = false;
        }
        check("Wistoria 13..24 升序", wOk, join(wg));

        // 中文集号
        String cn = s.sortPlayUrls("第10集$u10#第2集$u2#第1集$u1");
        List<String> cg = labels(cn);
        check("第1/2/10集", cg.get(0).equals("第1集") && cg.get(1).equals("第2集") && cg.get(2).equals("第10集"), join(cg));

        // SxxExx
        String se = s.sortPlayUrls("S01E10$u10#S01E02$u2#S01E01$u1");
        List<String> sg = labels(se);
        check("S01E01/02/10", sg.get(0).equals("S01E01") && sg.get(1).equals("S01E02") && sg.get(2).equals("S01E10"), join(sg));

        // 多条线路各自排序
        String multi = s.sortPlayUrls("第2集$u2#第1集$u1$$$第3集$v3#第2集$v2#第1集$v1");
        check("多线路各自排序", multi.equals("第1集$u1#第2集$u2$$$第1集$v1#第2集$v2#第3集$v3"), multi);

        // 回归：同一目录里混有字体包、S3 带季号、S2 无季号等标签时，
        // 比较器必须是全序，不能抛 Comparison method violates its general contract!
        List<String> mixedSpecial = new ArrayList<String>(Arrays.asList(
                "[MAI&XKsub&MMSUB] Enen no Shouboutai [Fonts].zip（压缩包，需下载解压）",
                "[MAI] Enen no Shouboutai S3 [24][WebRip 2160p HEVC-10bit AAC SRTx2].mkv",
                "[MAI] Enen no Shouboutai S3 [01][WebRip 2160p HEVC-10bit AAC SRT].mkv",
                "[MAI] Enen no Shouboutai - Ni no Shou [24][Ma10p_2160p][x265_flac_ass].mkv",
                "[MAI] Enen no Shouboutai - Ni no Shou [01][Ma10p_2160p][x265_flac_ass].mkv",
                "[MAI] Enen no Shouboutai - Ni no Shou [NCOP02][Ma10p_2160p][x265_flac].mkv"));
        boolean specialOk = true;
        String specialGot = "";
        try {
            List<String> specialSorted = labels(s.sortPlayUrls(play(mixedSpecial)));
            specialGot = join(specialSorted);
            specialOk = specialSorted.size() == mixedSpecial.size();
        } catch (Throwable e) {
            specialOk = false;
            specialGot = String.valueOf(e);
        }
        check("混合字体包/特典时排序不抛异常", specialOk, specialGot);

        // 同一线路里来自两个子目录（如不同季/画质）时，先按目录分组、组内排序，
        // 不能把不同目录结构的集数混在一起按集号交错。
        String grouped = s.sortPlayUrls(
                "Z [02]$4k:own:pwd:dirB:f2#A [01]$4k:own:pwd:dirA:f1"
                + "#Z [01]$4k:own:pwd:dirB:f1#A [02]$4k:own:pwd:dirA:f2");
        String groupedWant = "Z [01]$4k:own:pwd:dirB:f1#Z [02]$4k:own:pwd:dirB:f2"
                + "#A [01]$4k:own:pwd:dirA:f1#A [02]$4k:own:pwd:dirA:f2";
        check("同一线路按子目录结构分组排序", grouped.equals(groupedWant), grouped);

        // 新格式 id 带目录结构组 fid：SPs 等子目录即使 parent fid 不同，只要属于同一季/画质组，也归到同一组排序。
        String groupedGroup = s.sortPlayUrls(
                "X [02]$4k:own:pwd:par1:f2:grpA#Y [01]$4k:own:pwd:par2:f1:grpB"
                + "#X [01]$4k:own:pwd:par3:f1:grpA");
        String groupedGroupWant = "X [01]$4k:own:pwd:par3:f1:grpA#X [02]$4k:own:pwd:par1:f2:grpA"
                + "#Y [01]$4k:own:pwd:par2:f1:grpB";
        check("同目录结构组跨子目录合并排序", groupedGroup.equals(groupedGroupWant), groupedGroup);
        check("文件大小前缀", "[69.43MB]".equals(Anime4KGuard.fileSizeTag("72800000")) && "[1.02GB]".equals(Anime4KGuard.fileSizeTag("1095000000")), Anime4KGuard.fileSizeTag("72800000"));

        System.out.println(failed == 0 ? "\n全部通过 ✅" : "\n有 " + failed + " 项不通过 ❌");
        System.exit(failed == 0 ? 0 : 1);
    }

    private static String illya(int season, int ep) {
        String size = season == 4 ? "1.91" : "1.45";
        String title = season == 4
                ? "4.魔法少女☆伊莉雅3rei!! FLsnowMAIMa10p_2160p [MAI] Fate / Kaleid Liner Prisma Illya 3rei!! "
                : "1.魔法少女☆伊莉雅FLsnowMAIMa10p_2160p [MAI] Fate / Kaleid Liner Prisma Illya ";
        return "[" + size + "GB] " + title + String.format("[%02d]", ep)
                + "[Ma10p_2160p][x265_flac_aac_ass].mkv";
    }

    private static int gotSeason(String label) {
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\]\\s*(\\d{1,2})[.、．]").matcher(label);
        return m.find() ? Integer.parseInt(m.group(1)) : 0;
    }

    private static int gotEp(String label) {
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\[(\\d{1,3})\\]").matcher(label);
        int last = -1;
        while (m.find()) last = Integer.parseInt(m.group(1));
        if (last >= 0) return last;
        m = java.util.regex.Pattern.compile(" - (\\d{1,3})").matcher(label);
        if (m.find()) return Integer.parseInt(m.group(1));
        m = java.util.regex.Pattern.compile("第(\\d{1,3})集").matcher(label);
        if (m.find()) return Integer.parseInt(m.group(1));
        m = java.util.regex.Pattern.compile("E(\\d{1,3})").matcher(label);
        if (m.find()) return Integer.parseInt(m.group(1));
        return -1;
    }
}
