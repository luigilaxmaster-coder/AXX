package com.axx.mobile;

import android.content.Context;
import android.util.AtomicFile;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * The lyric of the song playing on the PC, for the lyrics widget. It lives only in the app's private storage, holds only the
 * current song (a new song replaces it; turning the widget off, forgetting the PC or a song with no synchronized lyric clears
 * it) and only ever contains what the PC sent: synchronized lines of at most 160 characters. Nothing is looked up by the phone.
 */
final class AxxLyricsStore {
    private AxxLyricsStore() {}

    static final String FILE = "lyrics-state.json";
    private static final String[] STATES = {"synced", "same", "plain", "missing", "instrumental", "busy", "unavailable", "no_media", "hidden", "disabled", "metadata_required"};
    static final int MAX_LINES = 1500, MAX_TEXT = 160;

    private static boolean known(String state) {
        for (String candidate : STATES) if (candidate.equals(state)) return true;
        return false;
    }

    private static double number(JSONObject source, String key, double low, double high, double fallback) {
        Object value = source.opt(key);
        if (!(value instanceof Number)) return fallback;
        double number = ((Number) value).doubleValue();
        return Double.isNaN(number) || Double.isInfinite(number) || number < low || number > high ? fallback : number;
    }

    private static String text(Object value, int max) {
        if (!(value instanceof String)) return null;
        String clean = ((String) value).trim();
        if (clean.length() > 4 * max) return null;
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < clean.length() && out.length() < max; i++) if (!Character.isISOControl(clean.charAt(i))) out.append(clean.charAt(i));
        return out.toString();
    }

    /** The PC's /v1/lyrics answer, re-validated field by field, merged with what is already held when it says "same". */
    static JSONObject merge(JSONObject answer, JSONObject held, long now) throws Exception {
        String state = answer.optString("state", "");
        if (!known(state)) throw new IllegalArgumentException("Unknown lyrics state");
        JSONObject out = new JSONObject().put("version", 1).put("state", state).put("fetched", now).put("anchor", now);
        String key = answer.optString("track_key", "");
        if (key.matches("[0-9a-f]{16}")) out.put("track_key", key);
        for (String field : new String[]{"title", "artist"}) {
            String value = text(answer.opt(field), 120);
            if (value != null) out.put(field, value);
        }
        out.put("duration", number(answer, "duration", 0, 3600, 0)).put("position", number(answer, "position", 0, 3600, 0)).put("rate", number(answer, "rate", 0, 8, 1))
            .put("playing", answer.optBoolean("playing", false)).put("advancing", answer.optBoolean("advancing", true));
        JSONArray lines = new JSONArray();
        if ("same".equals(state) && held != null && key.equals(held.optString("track_key")) && held.optJSONArray("lines") != null) {
            lines = held.getJSONArray("lines");
            out.put("state", "synced");
        } else if ("synced".equals(state)) {
            JSONArray source = answer.optJSONArray("lines");
            double last = 0;
            for (int i = 0; source != null && i < Math.min(source.length(), MAX_LINES); i++) {
                JSONObject row = source.optJSONObject(i);
                if (row == null) continue;
                double at = number(row, "at", 0, 3600, -1);
                String line = text(row.opt("text"), MAX_TEXT);
                if (at < last || line == null) continue;
                lines.put(new JSONArray().put(at).put(line));
                last = at;
            }
            if (lines.length() == 0) out.put("state", "missing");
        } else if ("same".equals(state)) {
            throw new IllegalStateException("The PC assumed lines this phone does not hold");
        }
        return out.put("lines", lines);
    }

    static JSONObject read(Context context) {
        try {
            JSONObject raw = new JSONObject(new String(new AtomicFile(new File(context.getFilesDir(), FILE)).readFully(), StandardCharsets.UTF_8));
            return raw.optInt("version", 0) == 1 && known(raw.optString("state")) ? raw : null;
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    static void write(Context context, JSONObject state) throws Exception {
        AtomicFile file = new AtomicFile(new File(context.getFilesDir(), FILE));
        FileOutputStream output = null;
        try {
            output = file.startWrite();
            output.write(state.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw error;
        }
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), FILE)).delete();
    }

    /** Where the song is now: the position the PC reported plus the time since this phone received it. */
    static double positionNow(JSONObject state, long now) {
        double moved = state.optBoolean("playing") && state.optBoolean("advancing", true) ? (now - state.optLong("anchor", now)) / 1000.0 * state.optDouble("rate", 1) : 0;
        double duration = state.optDouble("duration", 0);
        return Math.min(duration > 0 ? duration : 3600, Math.max(0, state.optDouble("position", 0) + moved));
    }

    /** Index of the line being sung (-1 before the first line). */
    static int indexAt(JSONArray lines, double position) {
        int lo = 0, hi = lines.length();
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (lines.optJSONArray(mid).optDouble(0) <= position) lo = mid + 1; else hi = mid;
        }
        return lo - 1;
    }

    /** Milliseconds until the next line starts, kept between 1.5 and 8 s so the widget neither lags a line nor wakes up needlessly. */
    static long msToNextLine(JSONObject state, long now) {
        JSONArray lines = state == null ? null : state.optJSONArray("lines");
        if (state == null || lines == null || lines.length() == 0 || !state.optBoolean("playing") || !state.optBoolean("advancing", true)) return 8000;
        double position = positionNow(state, now);
        int next = indexAt(lines, position) + 1;
        if (next >= lines.length()) return 8000;
        double rate = Math.max(0.25, state.optDouble("rate", 1));
        return Math.max(1500, Math.min(8000, (long) ((lines.optJSONArray(next).optDouble(0) - position) / rate * 1000) + 150));
    }
}
