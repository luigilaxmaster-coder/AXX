package com.axx.mobile;

/** Small deterministic rules shared by the Android bridge and widget. */
final class AxxMediaPolicy {
    private AxxMediaPolicy() {}
    static boolean validSource(String source) {
        return "PC_REMOTE".equals(source) || "PHONE_LOCAL".equals(source);
    }
    static boolean listenerEnabled(String flat, String full, String shortened) {
        if (flat == null || full == null || shortened == null) return false;
        for (String item : flat.split(":")) if (full.equals(item) || shortened.equals(item)) return true;
        return false;
    }
    static boolean supports(long available, long action) { return action != 0 && (available & action) == action; }
    static boolean validSeek(Long position, long duration) {
        return position != null && position >= 0 && (duration <= 0 || position <= duration);
    }
    static long projectedPosition(long position, long updated, long now, long duration, float rate, boolean playing) {
        if (position < 0) return -1;
        double projected = position;
        if (playing && updated > 0 && now >= updated && Float.isFinite(rate) && rate > 0 && rate <= 8)
            projected += (now - updated) * (double) rate;
        if (duration > 0) projected = Math.min(duration, projected);
        return (long) Math.max(0, Math.min(Long.MAX_VALUE, projected));
    }
}
