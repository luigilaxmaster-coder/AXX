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

    /** The local path is derived from a live session and opt-in memory cache; PC data stays separate. */
    static JSONObject readForDisplay(Context context) {
        return AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))
            ? AxxLocalLyrics.widgetState(context) : read(context);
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
        new AtomicFile(new File(context.getFilesDir(), LOOK_FILE)).delete();
    }

    // ---- the look (palette, typeface, style) and the finished composition of each phrase, computed by the app's engine ----
    static final String LOOK_FILE = "lyrics-look.json";
    private static final String[] FONTS = {"system", "serif", "mono"};
    private static final String[] LOOK_STYLES = {"adaptive", "architectural", "typo-stack", "cascade", "beat-impact", "echo", "minimal", "swiss", "brutalist", "karaoke", "elastic", "fragment", "orbital", "ribbon", "liquid", "chromatic", "oversized"};
    private static final String[] DECO_KINDS = {"rule", "bar", "frame"};
    static final int MAX_CHUNKS = 1500, MAX_WORDS = 14;

    private static boolean oneOf(String[] list, String value) {
        for (String candidate : list) if (candidate.equals(value)) return true;
        return false;
    }

    private static boolean colour(String value) { return value != null && value.matches("#[0-9a-fA-F]{6}"); }

    /** Re-validates what the app sent, field by field; anything outside the allowed shapes and ranges is rejected as a whole. */
    static JSONObject sanitizeLook(JSONObject in) throws Exception {
        if (in == null || in.optInt("version", 0) != 1) throw new IllegalArgumentException("Invalid lyrics look");
        String font = in.optString("font", ""), style = in.optString("style", "");
        double box = number(in, "W", 100, 2000, -1), boxH = number(in, "H", 100, 2000, -1), weight = number(in, "weight", 300, 900, -1);
        JSONObject pal = in.optJSONObject("palette");
        if (!oneOf(FONTS, font) || !oneOf(LOOK_STYLES, style) || box < 0 || boxH < 0 || weight < 0 || pal == null) throw new IllegalArgumentException("Invalid lyrics look");
        JSONObject palette = new JSONObject();
        for (String key : new String[]{"bg", "text", "dim", "active"}) {
            String value = pal.optString(key, "");
            if (!colour(value)) throw new IllegalArgumentException("Invalid lyrics palette");
            palette.put(key, value);
        }
        for (String key : new String[]{"accent", "echo"}) {   // the two glow colours; older looks have none and fall back to the active colour
            String value = pal.optString(key, palette.getString("active"));
            if (!colour(value)) throw new IllegalArgumentException("Invalid lyrics palette");
            palette.put(key, value);
        }
        String key = in.optString("trackKey", "");
        JSONObject out = new JSONObject().put("version", 1).put("font", font).put("style", style).put("W", box).put("H", boxH).put("weight", weight).put("palette", palette)
            .put("reduced", in.optBoolean("reduced", false)).put("trackKey", key.matches("[0-9a-f]{16}") ? key : "");
        JSONArray chunks = new JSONArray(), source = in.optJSONArray("chunks");
        for (int i = 0; source != null && i < Math.min(source.length(), MAX_CHUNKS); i++) {
            JSONObject chunk = source.optJSONObject(i), clean = new JSONObject();
            JSONArray words = chunk == null ? null : chunk.optJSONArray("words"), keep = new JSONArray();
            if (words == null || words.length() == 0 || words.length() > MAX_WORDS) continue;
            double start = number(chunk, "s", 0, 36_000_000, -1), end = number(chunk, "e", 0, 36_000_000, -1);
            if (start < 0 || end < start || !oneOf(LOOK_STYLES, chunk.optString("style", ""))) continue;
            boolean ok = true;
            for (int k = 0; k < words.length() && ok; k++) {
                JSONObject w = words.optJSONObject(k);
                String text = w == null ? null : text(w.opt("t"), 60);
                double x = w == null ? -1 : number(w, "x", -2000, 4000, Double.NaN), y = w == null ? -1 : number(w, "y", -2000, 4000, Double.NaN), ww = w == null ? -1 : number(w, "w", 1, 4000, -1),
                    h = w == null ? -1 : number(w, "h", 1, 4000, -1), p = w == null ? -1 : number(w, "p", 4, 800, -1), r = w == null ? 1 : w.optDouble("r", 1);
                if (text == null || text.isEmpty() || Double.isNaN(x) || Double.isNaN(y) || ww < 0 || h < 0 || p < 0 || !(r == 0 || r == 90 || r == -90)) { ok = false; break; }
                String block = w.optString("b", "");
                if (!block.isEmpty() && !colour(block)) { ok = false; break; }
                keep.put(new JSONObject().put("t", text).put("x", x).put("y", y).put("w", ww).put("h", h).put("p", p).put("r", (int) r).put("a", w.optInt("a", 0) == 1 ? 1 : 0)
                    .put("o", w.optInt("o", 0) == 1 ? 1 : 0).put("b", block));
            }
            if (!ok) continue;
            JSONArray decoration = new JSONArray(), rawDeco = chunk.optJSONArray("d");
            for (int d = 0; rawDeco != null && d < Math.min(rawDeco.length(), 8); d++) {
                JSONObject shape = rawDeco.optJSONObject(d);
                if (shape == null || !oneOf(DECO_KINDS, shape.optString("k", "")) || !colour(shape.optString("c", ""))) continue;
                double x1 = number(shape, "x1", -4000, 4000, Double.NaN), y1 = number(shape, "y1", -4000, 4000, Double.NaN), x2 = number(shape, "x2", -4000, 4000, Double.NaN), y2 = number(shape, "y2", -4000, 4000, Double.NaN);
                if (Double.isNaN(x1) || Double.isNaN(y1) || Double.isNaN(x2) || Double.isNaN(y2)) continue;
                decoration.put(new JSONObject().put("k", shape.optString("k")).put("x1", x1).put("y1", y1).put("x2", x2).put("y2", y2).put("c", shape.optString("c")).put("a", number(shape, "a", 0, 1, 1)).put("w", number(shape, "w", 0, 24, 1)));
            }
            chunks.put(clean.put("s", start).put("e", end).put("style", chunk.optString("style")).put("words", keep).put("d", decoration));
        }
        return out.put("chunks", chunks);
    }

    static void writeLook(Context context, JSONObject look) throws Exception {
        AtomicFile file = new AtomicFile(new File(context.getFilesDir(), LOOK_FILE));
        FileOutputStream output = null;
        try {
            output = file.startWrite();
            output.write(sanitizeLook(look).toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw error;
        }
    }

    static JSONObject readLook(Context context) {
        try {
            return sanitizeLook(new JSONObject(new String(new AtomicFile(new File(context.getFilesDir(), LOOK_FILE)).readFully(), StandardCharsets.UTF_8)));
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    /** The chunk of the poster that covers `positionMs`, or null (no poster for this song, or between phrases). */
    static JSONObject chunkAt(JSONObject look, String trackKey, double positionMs) {
        JSONArray chunks = look == null ? null : look.optJSONArray("chunks");
        if (chunks == null || trackKey == null || trackKey.isEmpty() || !trackKey.equals(look.optString("trackKey"))) return null;
        JSONObject best = null;
        for (int i = 0; i < chunks.length(); i++) {
            JSONObject chunk = chunks.optJSONObject(i);
            if (chunk.optDouble("s") <= positionMs) best = chunk; else break;
        }
        return best != null && positionMs <= best.optDouble("e") + 400 ? best : null;
    }

    /** Where the song is now: the position the PC reported plus the time since this phone received it. */
    static double positionNow(JSONObject state, long now) {
        long elapsed = AxxLocalMedia.PHONE.equals(state.optString("source_id"))
            ? Math.max(0, android.os.SystemClock.elapsedRealtime() - state.optLong("anchor_elapsed", android.os.SystemClock.elapsedRealtime()))
            : Math.max(0, now - state.optLong("anchor", now));
        double moved = state.optBoolean("playing") && state.optBoolean("advancing", true) ? elapsed / 1000.0 * state.optDouble("rate", 1) : 0;
        double duration = state.optDouble("duration", 0);
        return Math.min(duration > 0 ? duration : 3600, Math.max(0, state.optDouble("position", 0) + moved));
    }

    /** The widget shows a phrase this long before it is sung: the alarm and the repaint take a moment, and an early line reads as in sync while a late one reads as lagging. */
    static final double LEAD = 0.25;

    static double positionShown(JSONObject state, long now) { return positionNow(state, now) + LEAD; }

    /** Index of the line being sung (-1 before the first line). */
    static int indexAt(JSONArray lines, double position) {
        int lo = 0, hi = lines.length();
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (lines.optJSONArray(mid).optDouble(0) <= position) lo = mid + 1; else hi = mid;
        }
        return lo - 1;
    }

    /** Milliseconds until the shown position reaches the next line: the repaint lands LEAD seconds before the line is sung. Between 0.35 and 8 s. */
    static long msToNextLine(JSONObject state, long now) {
        JSONArray lines = state == null ? null : state.optJSONArray("lines");
        if (state == null || lines == null || lines.length() == 0 || !state.optBoolean("playing") || !state.optBoolean("advancing", true)) return 8000;
        double position = positionShown(state, now);
        int next = indexAt(lines, position) + 1;
        if (next >= lines.length()) return 8000;
        double rate = Math.max(0.25, state.optDouble("rate", 1));
        return Math.max(350, Math.min(8000, (long) ((lines.optJSONArray(next).optDouble(0) - position) / rate * 1000) + 20));
    }
}
