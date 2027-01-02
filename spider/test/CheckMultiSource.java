package com.github.catvod.spider;

import java.util.ArrayList;
import java.util.List;

/** 本地自检：重复番剧的两份来源合成 夸父原1/2、夸父智1/2。 */
public class CheckMultiSource {
    private static int failed = 0;

    private static void check(String what, boolean ok, String got) {
        System.out.println((ok ? "✅ " : "❌ ") + what + " = " + got);
        if (!ok) failed++;
    }

    public static void main(String[] args) {
        Anime4KGuard s = new Anime4KGuard();
        List<String[]> results = new ArrayList<String[]>();
        results.add(new String[]{"夸父原$$$夸父智", "第1集$a1#第2集$a2$$$第1集$s1#第2集$s2"});
        results.add(new String[]{"夸父原$$$夸父智", "第1集$b1#第2集$b2$$$第1集$t1#第2集$t2"});
        String[] merged = s.combineSourceLines(results);
        check("线路顺序", merged != null && "夸父原1$$$夸父智1$$$夸父原2$$$夸父智2".equals(merged[0]),
                merged == null ? "null" : merged[0]);
        check("播放顺序", merged != null && "第1集$a1#第2集$a2$$$第1集$s1#第2集$s2$$$第1集$b1#第2集$b2$$$第1集$t1#第2集$t2".equals(merged[1]),
                merged == null ? "null" : merged[1]);

        List<String[]> one = new ArrayList<String[]>();
        one.add(null);
        one.add(new String[]{"夸父原$$$夸父智", "第1集$b1$$$第1集$t1"});
        String[] onlySecond = s.combineSourceLines(one);
        check("失败来源不占位", onlySecond != null && "夸父原2$$$夸父智2".equals(onlySecond[0]),
                onlySecond == null ? "null" : onlySecond[0]);
        check("取流前归一化原1", "夸父原".equals(Anime4KGuard.baseFlag("夸父原1")), Anime4KGuard.baseFlag("夸父原1"));
        check("取流前归一化智2", "夸父智".equals(Anime4KGuard.baseFlag("夸父智2")), Anime4KGuard.baseFlag("夸父智2"));

        System.out.println(failed == 0 ? "\n全部通过 ✅" : "\n有 " + failed + " 项不通过 ❌");
        System.exit(failed == 0 ? 0 : 1);
    }
}
