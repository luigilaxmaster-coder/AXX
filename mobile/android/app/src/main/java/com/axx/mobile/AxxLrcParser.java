package com.axx.mobile;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Parses line timestamps only; no guessed word timings. */
final class AxxLrcParser {
    static final int MAX_CHARS = 180_000, MAX_LINES = 1500, MAX_LINE_TEXT = 160;
    private static final Pattern TIME = Pattern.compile("\\[(\\d{1,3}):([0-5]\\d)(?:[.:](\\d{1,3}))?\\]");
    private static final Pattern OFFSET = Pattern.compile("\\[offset:([+-]?\\d{1,6})\\]", Pattern.CASE_INSENSITIVE);
    static final class Line {
        final long atMs;
        final String text;
        Line(long atMs, String text) { this.atMs = atMs; this.text = text; }
    }
    private AxxLrcParser() {}
    static List<Line> parse(String lrc) {
        List<Line> result = new ArrayList<>();
        if (lrc == null || lrc.length() > MAX_CHARS) return result;
        Matcher offsetTag = OFFSET.matcher(lrc);
        long offset = offsetTag.find() ? Long.parseLong(offsetTag.group(1)) : 0L;
        String[] rows = lrc.split("\\r?\\n", 4001);
        for (int i = 0; i < Math.min(rows.length, 4000) && result.size() < MAX_LINES; i++) {
            Matcher tags = TIME.matcher(rows[i]);
            List<Long> times = new ArrayList<>();
            int end = 0;
            while (tags.find() && times.size() < MAX_LINES) {
                String fraction = tags.group(3);
                int ms = fraction == null ? 0 : Integer.parseInt((fraction + "00").substring(0, 3));
                long at = (Long.parseLong(tags.group(1)) * 60 + Long.parseLong(tags.group(2))) * 1000 + ms + offset;
                if (at >= 0 && at <= 3_600_000) times.add(at);
                end = tags.end();
            }
            if (end == 0) continue;
            String text = rows[i].substring(end).replaceAll("[\\p{Cntrl}]", "").trim();
            if (text.length() > MAX_LINE_TEXT) text = text.substring(0, MAX_LINE_TEXT);
            for (long at : times) {
                if (result.size() == MAX_LINES) break;
                result.add(new Line(at, text));
            }
        }
        Collections.sort(result, Comparator.comparingLong(line -> line.atMs));
        return result;
    }
}
