package com.axx.mobile;

/** Rejects old completions, including an A→B→A track transition. */
final class AxxLyricsGeneration {
    private long generation;
    private String key = "";
    synchronized long begin(String track) { key = track; return ++generation; }
    synchronized void invalidateIfChanged(String track) {
        if (!key.equals(track)) { key = track; generation++; }
    }
    synchronized void invalidate() { key = ""; generation++; }
    synchronized boolean current(long ticket, String track) { return ticket == generation && key.equals(track); }
    static boolean shouldSchedule(boolean awake, boolean playing, boolean synced, int currentLine, int lineCount) {
        return awake && playing && synced && lineCount > 0 && currentLine + 1 < lineCount;
    }
}
