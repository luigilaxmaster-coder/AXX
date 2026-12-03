package com.axx.mobile;

import android.content.Context;
import android.os.SystemClock;
import com.getcapacitor.JSObject;
import com.getcapacitor.PluginCall;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Future;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Opt-in, ephemeral LRCLIB lookup for the current Spotify session.
 * Contract: https://lrclib.net/docs ; access to the API is public, but API
 * access does not assert copyright clearance for individual lyrics.
 * Only title, artist, album and duration are sent. No account credentials.
 */
final class AxxLocalLyrics {
    private static final int MAX_BYTES = 512 * 1024, MAX_CACHE = 32;
    private static final long CACHE_MS = 6 * 60 * 60_000L;
    private static final Object LOCK = new Object();
    private static final AxxLyricsGeneration GENERATION = new AxxLyricsGeneration();
    private static final ThreadPoolExecutor WORK = new ThreadPoolExecutor(0, 1, 15, TimeUnit.SECONDS, new ArrayBlockingQueue<>(1));
    private static final Map<String, CacheEntry> CACHE = new LinkedHashMap<String, CacheEntry>(32, .75f, true) {
        @Override protected boolean removeEldestEntry(Map.Entry<String, CacheEntry> entry) { return size() > MAX_CACHE; }
    };
    private static String currentKey = "";
    private static PluginCall currentCall;
    private static Future<?> currentFuture;
    private static HttpURLConnection connection;
    private static long lastRequest, retryAfter;

    private static final class CacheEntry {
        final long expires;
        final String value;
        CacheEntry(long expires, String value) { this.expires = expires; this.value = value; }
    }
    private AxxLocalLyrics() {}
    private static String norm(String text) {
        return AxxLyricsMatch.normalized(text);
    }
    private static String key(JSONObject s) {
        if (s == null || !"available".equals(s.optString("status"))) return "";
        return s.optString("session_id") + "\u001f" + s.optString("track_id") + "\u001f"
            + norm(s.optString("title")) + "\u001f" + norm(s.optString("artist")) + "\u001f"
            + norm(s.optString("album")) + "\u001f" + s.optLong("duration_ms");
    }
    private static String trackKey(JSONObject snapshot) throws Exception {
        byte[] hash = MessageDigest.getInstance("SHA-256").digest(key(snapshot).getBytes(StandardCharsets.UTF_8));
        StringBuilder out = new StringBuilder(16);
        for (int i = 0; i < 8; i++) out.append(String.format(Locale.ROOT, "%02x", hash[i] & 0xff));
        return out.toString();
    }
    static void mediaChanged(Context context) {
        String next = "";
        try {
            if (AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))) next = key(AxxLocalMedia.snapshot(context));
        } catch (Exception ignored) { }
        synchronized (LOCK) {
            if (currentCall != null && !currentKey.equals(next)) cancelLocked("La pista cambió");
        }
    }
    static void cancel() { synchronized (LOCK) { cancelLocked("Búsqueda cancelada"); } }
    /**
     * Derive the widget's view exclusively from an explicitly requested,
     * in-memory result and the current Android media session. Never performs I/O.
     */
    static JSONObject widgetState(Context context) {
        try {
            JSONObject s = AxxLocalMedia.snapshot(context);
            String status = s.optString("status");
            if (!"available".equals(status)) return new JSONObject().put("state", status);
            String track = key(s);
            synchronized (LOCK) {
                CacheEntry hit = CACHE.get(track);
                if (hit == null) return new JSONObject().put("state", "lookup_required");
                if (hit.expires <= SystemClock.elapsedRealtime()) return new JSONObject().put("state", "stale");
                JSONObject result = new JSONObject(hit.value);
                JSONObject state = new JSONObject().put("state", result.optString("state"))
                    .put("source_id", AxxLocalMedia.PHONE).put("track_key", trackKey(s)).put("title", s.optString("title")).put("artist", s.optString("artist"));
                if (!"synced".equals(result.optString("state"))) return state;
                if (s.isNull("position_projected_ms") || !s.has("position_projected_ms"))
                    return state.put("state", "position_unknown");
                JSONArray lines = new JSONArray(), incoming = result.optJSONArray("lines");
                for (int i = 0; incoming != null && i < incoming.length(); i++) {
                    JSONObject line = incoming.optJSONObject(i);
                    if (line != null) lines.put(new JSONArray().put(line.optDouble("at")).put(line.optString("text")));
                }
                if (lines.length() == 0) return state.put("state", "missing");
                double rate = s.isNull("playback_rate") ? 0 : s.optDouble("playback_rate", 0);
                return state.put("lines", lines).put("duration", s.optLong("duration_ms") / 1000.0)
                    .put("position", s.optLong("position_projected_ms") / 1000.0)
                    .put("anchor_elapsed", s.optLong("observed_elapsed_ms"))
                    .put("rate", rate).put("playing", "playing".equals(s.optString("playback_state")) && rate > 0)
                    .put("advancing", true);
            }
        } catch (Exception unavailable) {
            try { return new JSONObject().put("state", "unavailable"); }
            catch (Exception impossible) { return null; }
        }
    }
    private static void refreshWidget(Context context) {
        if (AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))) AxxLyricsWidget.onLocalSessionChanged(context);
    }
    private static void cancelLocked(String message) {
        GENERATION.invalidate();
        currentKey = "";
        if (connection != null) { connection.disconnect(); connection = null; }
        if (currentFuture != null) { currentFuture.cancel(true); currentFuture = null; WORK.purge(); }
        if (currentCall != null) { PluginCall old = currentCall; currentCall = null; old.reject(message, "STALE"); }
    }
    static void lookup(Context context, PluginCall call) {
        final Context app = context.getApplicationContext();
        final JSONObject snapshot;
        try {
            if (!AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(app))) {
                call.resolve(new JSObject().put("state", "phone_source_required")); return;
            }
            snapshot = AxxLocalMedia.snapshot(app);
            String status = snapshot.optString("status");
            if (!"available".equals(status)) { call.resolve(new JSObject().put("state", status)); return; }
            if (snapshot.optString("title").isEmpty() || snapshot.optString("artist").isEmpty()) {
                call.resolve(new JSObject().put("state", "metadata_required")); return;
            }
        } catch (Exception e) { call.reject("No se pudo leer la pista"); return; }
        final String track = key(snapshot);
        synchronized (LOCK) {
            cancelLocked("Se inició una búsqueda más reciente");
            long now = SystemClock.elapsedRealtime();
            CacheEntry hit = CACHE.get(track);
            if (hit != null && hit.expires > now) {
                try {
                    call.resolve(JSObject.fromJSONObject(new JSONObject(hit.value).put("cached", true)));
                    refreshWidget(app);
                }
                catch (Exception e) { call.reject("Caché de letras no disponible"); }
                return;
            }
            if (now < retryAfter) {
                call.resolve(new JSObject().put("state", "rate_limited").put("retry_after_ms", retryAfter - now)); return;
            }
            currentKey = track;
            currentCall = call;
            long ticket = GENERATION.begin(track);
            try { currentFuture = WORK.submit(() -> run(app, snapshot, track, ticket)); }
            catch (RuntimeException busy) { currentCall = null; currentKey = ""; call.reject("Búsqueda ocupada", "BUSY"); }
        }
    }
    private static void run(Context app, JSONObject snapshot, String track, long ticket) {
        JSONObject result;
        try {
            long wait;
            synchronized (LOCK) { wait = Math.max(0, 300 - (SystemClock.elapsedRealtime() - lastRequest)); }
            if (wait > 0) Thread.sleep(wait);
            synchronized (LOCK) {
                if (!GENERATION.current(ticket, track)) return;
                lastRequest = SystemClock.elapsedRealtime();
            }
            result = fetch(app, snapshot, track, ticket);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt(); return;
        } catch (Exception error) {
            try { result = new JSONObject().put("state", "unavailable").put("source", "LRCLIB"); }
            catch (Exception impossible) { return; }
        }
        synchronized (LOCK) {
            if (!GENERATION.current(ticket, track) || currentCall == null) return;
            try {
                if (!AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(app)) || !track.equals(key(AxxLocalMedia.snapshot(app)))) {
                    cancelLocked("La pista cambió"); return;
                }
                String state = result.optString("state");
                long ttl = "synced".equals(state) || "plain".equals(state) || "instrumental".equals(state) ? CACHE_MS
                    : "missing".equals(state) ? 300_000L : "rate_limited".equals(state)
                    ? Math.max(1000, Math.min(3_600_000, result.optLong("retry_after_ms", 60_000))) : 30_000L;
                CACHE.put(track, new CacheEntry(SystemClock.elapsedRealtime() + ttl, result.toString()));
                PluginCall done = currentCall; currentCall = null; currentFuture = null; currentKey = "";
                done.resolve(JSObject.fromJSONObject(result));
            } catch (Exception e) { cancelLocked("La sesión multimedia dejó de estar disponible"); }
        }
        refreshWidget(app);
    }
    private static JSONObject fetch(Context app, JSONObject s, String track, long ticket) throws Exception {
        String query = "track_name=" + encode(s.optString("title")) + "&artist_name=" + encode(s.optString("artist"));
        if (!s.optString("album").isEmpty()) query += "&album_name=" + encode(s.optString("album"));
        long durationMs = s.optLong("duration_ms");
        if (durationMs >= 1000 && durationMs <= 3_600_000) query += "&duration=" + (durationMs / 1000.0);
        HttpURLConnection c = (HttpURLConnection) new URL("https://lrclib.net/api/get?" + query).openConnection();
        synchronized (LOCK) {
            if (!GENERATION.current(ticket, track)) { c.disconnect(); throw new InterruptedException(); }
            connection = c;
        }
        try {
            c.setInstanceFollowRedirects(false); c.setConnectTimeout(10_000); c.setReadTimeout(10_000);
            String version;
            try { version = app.getPackageManager().getPackageInfo(app.getPackageName(), 0).versionName; }
            catch (Exception ignored) { version = "unknown"; }
            c.setRequestProperty("User-Agent", "AXX Android/" + version + " (https://github.com/luigilaxmaster-coder/AXX)");
            c.setRequestProperty("Accept", "application/json");
            int code = c.getResponseCode();
            if (code == 404) return response("missing", s);
            if (code == 429) {
                long seconds = 60;
                try { seconds = Long.parseLong(c.getHeaderField("Retry-After")); } catch (Exception ignored) { }
                seconds = Math.max(1, Math.min(3600, seconds));
                synchronized (LOCK) { retryAfter = SystemClock.elapsedRealtime() + seconds * 1000; }
                return response("rate_limited", s).put("retry_after_ms", seconds * 1000);
            }
            if (code != 200 || c.getContentType() == null || !c.getContentType().toLowerCase(Locale.ROOT).startsWith("application/json"))
                return response("unavailable", s);
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream stream = c.getInputStream()) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = stream.read(buffer)) != -1) {
                    if (bytes.size() + count > MAX_BYTES) throw new IllegalArgumentException("Response too large");
                    bytes.write(buffer, 0, count);
                }
            }
            JSONObject record = new JSONObject(new String(bytes.toByteArray(), StandardCharsets.UTF_8));
            double remoteDuration = record.optDouble("duration", Double.NaN);
            boolean checkDuration = durationMs >= 1000 && durationMs <= 3_600_000;
            String mismatch = AxxLyricsMatch.mismatch(s.optString("title"), s.optString("artist"), s.optString("album"), durationMs,
                record.optString("trackName"), record.optString("artistName"), record.optString("albumName"), remoteDuration);
            if (!mismatch.isEmpty()) return response("missing", s).put("reason", mismatch);
            if (record.optBoolean("instrumental", false)) return response("instrumental", s);
            JSONArray lines = new JSONArray();
            for (AxxLrcParser.Line line : AxxLrcParser.parse(record.optString("syncedLyrics", "")))
                lines.put(new JSONObject().put("at", line.atMs / 1000.0).put("text", line.text));
            if (lines.length() > 0)
                return response("synced", s).put("lines", lines).put("timing", "LINE_EXACT")
                    .put("duration_verified", checkDuration);
            String plain = record.optString("plainLyrics", "");
            if (plain.length() > AxxLrcParser.MAX_CHARS) plain = "";
            return response(plain.isEmpty() ? "missing" : "plain", s).put("plain", plain);
        } finally {
            synchronized (LOCK) { if (connection == c) connection = null; }
            c.disconnect();
        }
    }
    private static JSONObject response(String state, JSONObject s) throws Exception {
        return new JSONObject().put("state", state).put("source", "LRCLIB").put("source_id", AxxLocalMedia.PHONE)
            .put("track_key", trackKey(s))
            .put("session_id", s.optString("session_id")).put("track_id", s.optString("track_id"))
            .put("title", s.optString("title")).put("artist", s.optString("artist"))
            .put("duration_ms", s.optLong("duration_ms")).put("cached", false);
    }
    private static String encode(String value) throws Exception { return URLEncoder.encode(value, "UTF-8"); }
}
