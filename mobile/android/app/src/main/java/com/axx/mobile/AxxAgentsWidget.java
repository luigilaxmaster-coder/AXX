package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.TextUtils;
import android.util.AtomicFile;
import android.view.View;
import android.widget.RemoteViews;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Home-screen plans for Claude Code, Codex and Antigravity. It only paints the last snapshot the app
 * stored: no service, no network and no credentials. Its age is always shown, and a PC that was
 * forgotten clears it. Agent colours mirror backend/mobile/widgets.py (test_widgets.py compares them).
 */
public class AxxAgentsWidget extends AppWidgetProvider {
    static final String STATE_FILE = "widgets-state.json";
    private static final String[] PROVIDERS = {"claude", "codex", "antigravity"};
    private static final String[] NAMES = {"Claude Code", "Codex", "Antigravity"};
    private static final int[] COLORS = {0xFFD97757, 0xFF10A37F, 0xFF4285F4};
    private static final String[] CONNECTIONS = {"connected", "reachable", "reported", "disconnected", "unknown"};
    private static final long STALE_MS = 20L * 60_000L;   // the 10-minute tick leaves room for one missed refresh
    private static final int MAX_PIXELS = 1_000_000;

    // ---- state: strict allowlist, rebuilt field by field ----

    private static int indexOf(String[] values, String value) {
        for (int i = 0; i < values.length; i++) if (values[i].equals(value)) return i;
        return -1;
    }

    private static String text(JSONObject source, String key, int max) {
        if (source.isNull(key)) return null;
        String value = source.optString(key, null);
        if (value == null || value.trim().isEmpty() || value.length() > max) return null;
        for (int i = 0; i < value.length(); i++) if (Character.isISOControl(value.charAt(i))) return null;
        return value.trim();
    }

    private static Double number(JSONObject source, String key, double low, double high) {
        Object value = source.opt(key);
        if (!(value instanceof Number)) return null;
        double number = ((Number) value).doubleValue();
        return Double.isNaN(number) || Double.isInfinite(number) || number < low || number > high ? null : number;
    }

    static JSONObject sanitize(JSONObject input) throws JSONException {
        if (input == null || input.optInt("version", 0) != 1) throw new IllegalArgumentException("Invalid widget snapshot");
        JSONArray rows = input.optJSONArray("agents");
        if (rows == null || rows.length() > PROVIDERS.length) throw new IllegalArgumentException("Invalid widget agents");
        JSONArray agents = new JSONArray();
        boolean[] seen = new boolean[PROVIDERS.length];
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            int slot = row == null ? -1 : indexOf(PROVIDERS, row.optString("provider", ""));
            if (slot < 0 || seen[slot]) throw new IllegalArgumentException("Invalid widget provider");
            seen[slot] = true;
            JSONObject clean = new JSONObject().put("provider", PROVIDERS[slot]);
            String plan = text(row, "plan", 60);
            if (plan != null) clean.put("plan", plan);
            clean.put("connection", CONNECTIONS[Math.max(0, indexOf(CONNECTIONS, row.optString("connection", "unknown")))]);
            clean.put("stale", row.optBoolean("stale", false));
            Double checked = number(row, "checked_at", 1, 1e11);
            if (checked != null) clean.put("checked_at", checked);
            JSONArray windows = new JSONArray();
            JSONArray source = row.optJSONArray("windows");
            for (int w = 0; source != null && w < Math.min(source.length(), 4); w++) {
                JSONObject item = source.optJSONObject(w);
                if (item == null) continue;
                Double percent = number(item, "remaining_percent", 0, 100), amount = number(item, "remaining_amount", 0, 1e15);
                if (percent == null && amount == null) continue;
                JSONObject window = new JSONObject().put("expired", item.optBoolean("expired", false));
                Double resets = number(item, "resets_at", 1, 1e11);
                if (resets != null) window.put("resets_at", resets);
                String label = text(item, "label", 40);
                window.put("label", label == null ? "Cuota" : label);
                if (percent != null) window.put("remaining_percent", percent);
                if (amount != null) window.put("remaining_amount", amount);
                windows.put(window);
            }
            clean.put("windows", windows);
            agents.put(clean);
        }
        JSONObject cleanRoot = new JSONObject().put("version", 1).put("hidden", input.optBoolean("hidden", false)).put("agents", agents);
        JSONObject rawOmnis = input.optJSONObject("omnis");
        if (rawOmnis != null) {
            JSONObject omnis = new JSONObject();
            String st = text(rawOmnis, "state", 24);
            omnis.put("state", st != null ? st : "unavailable");
            omnis.put("supervisor", rawOmnis.optBoolean("supervisor", false));
            omnis.put("autopilot", rawOmnis.optBoolean("autopilot", false));
            Double missions = number(rawOmnis, "active_missions", 0, 1000);
            omnis.put("active_missions", missions != null ? missions.intValue() : 0);
            String prof = text(rawOmnis, "profile", 32);
            if (prof != null) omnis.put("profile", prof);
            cleanRoot.put("omnis", omnis);
        }
        JSONObject rawUsage = input.optJSONObject("provider_usage");
        if (rawUsage != null) {
            JSONObject usage = new JSONObject();
            String st = text(rawUsage, "state", 24);
            usage.put("state", st != null ? st : "unavailable");
            Double genAt = number(rawUsage, "generated_at_ms", 1, 1e15);
            if (genAt != null) usage.put("generated_at_ms", genAt.longValue());
            JSONObject rawWin = rawUsage.optJSONObject("windows");
            if (rawWin != null) {
                JSONObject wins = new JSONObject();
                for (String period : new String[]{"day", "week", "month"}) {
                    JSONObject w = rawWin.optJSONObject(period);
                    if (w == null) continue;
                    JSONArray provs = new JSONArray();
                    JSONArray src = w.optJSONArray("providers");
                    for (int k = 0; src != null && k < Math.min(src.length(), 12); k++) {
                        JSONObject item = src.optJSONObject(k);
                        if (item == null) continue;
                        String pName = text(item, "provider", 60);
                        Double cost = number(item, "estimated_cost_usd", 0, 1e9);
                        Double reqs = number(item, "requests", 0, 1e9);
                        if (pName == null || cost == null) continue;
                        JSONObject pObj = new JSONObject().put("provider", pName).put("estimated_cost_usd", cost)
                            .put("requests", reqs != null ? reqs.intValue() : 0);
                        Double inTok = number(item, "reported_input_tokens", 0, 1e15);
                        Double outTok = number(item, "reported_output_tokens", 0, 1e15);
                        if (inTok != null) pObj.put("reported_input_tokens", inTok.longValue());
                        if (outTok != null) pObj.put("reported_output_tokens", outTok.longValue());
                        provs.put(pObj);
                    }
                    wins.put(period, new JSONObject().put("providers", provs));
                }
                usage.put("windows", wins);
            }
            cleanRoot.put("provider_usage", usage);
        }
        return cleanRoot;
    }

    static JSONObject readState(Context context) {
        try {
            byte[] bytes = new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).readFully();
            JSONObject raw = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
            return sanitize(raw).put("saved_at", raw.optLong("saved_at", 0));
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    static void store(Context context, JSONObject input) throws Exception {
        JSONObject state = sanitize(input).put("saved_at", System.currentTimeMillis());
        AxxStatusWidget.applyHidden(context, state.optBoolean("hidden", false));
        AtomicFile file = new AtomicFile(new File(context.getFilesDir(), STATE_FILE));
        FileOutputStream output = null;
        try {
            output = file.startWrite();
            output.write(state.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw error;
        }
        refreshAll(context);
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).delete();
        AxxCenterWidget.clear(context);
        AxxStatusWidget.clear(context);
        AxxAvatarWidget.clear(context);
        AxxLyricsStore.clear(context);
        refreshAll(context);
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxAgentsWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxAgentsWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
        AxxSingleAgentWidget.refreshAll(context);
        AxxUsageWidget.refreshAll(context);
    }

    // ---- rendering ----

    static String age(long savedAt) {
        long minutes = Math.max(0, (System.currentTimeMillis() - savedAt) / 60_000L);
        return minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : minutes < 1440 ? "hace " + Math.round(minutes / 60.0) + " h" : "hace " + Math.round(minutes / 1440.0) + " d";
    }

    /** A window the PC marked finished, or whose reset time has passed since, no longer describes the plan: its old percentage must not be shown as current. */
    static boolean finished(JSONObject window) {
        return window.optBoolean("expired", false) || (window.has("resets_at") && window.optDouble("resets_at") * 1000 < System.currentTimeMillis());
    }

    /** The first window that is still running, or null when there are none or all of them restarted. */
    static JSONObject live(JSONObject agent) {
        JSONArray windows = agent == null ? null : agent.optJSONArray("windows");
        for (int i = 0; windows != null && i < windows.length(); i++) if (!finished(windows.optJSONObject(i))) return windows.optJSONObject(i);
        return null;
    }

    /** How old the client's own report is (not when the phone last asked the PC), e.g. "20 h"; empty when it is recent or unknown. */
    static String reportAge(JSONObject agent) {
        double at = agent == null ? 0 : agent.optDouble("checked_at", 0);
        long minutes = at <= 0 ? 0 : Math.max(0, (System.currentTimeMillis() - (long) (at * 1000)) / 60_000L);
        return minutes < 30 ? "" : minutes < 1440 ? Math.round(minutes / 60.0) + " h" : Math.round(minutes / 1440.0) + " d";
    }

    private static String value(JSONObject agent, boolean hidden) {
        if (hidden) return "Oculto";
        JSONArray windows = agent.optJSONArray("windows");
        if (windows == null || windows.length() == 0) return "Sin cuota";
        JSONObject first = live(agent);
        String old = reportAge(agent), tail = old.isEmpty() ? "" : " · " + old;
        if (first == null) return "Reiniciada, sin dato" + tail;
        if (first.has("remaining_percent")) return Math.round(first.optDouble("remaining_percent")) + "% · " + first.optString("label", "Cuota") + tail;
        return String.format(java.util.Locale.forLanguageTag("es"), "%,.0f · %s", first.optDouble("remaining_amount"), first.optString("label", "Cuota")) + tail;
    }

    private static boolean stale(JSONObject state, JSONObject agent) {
        return agent.optBoolean("stale", false) || System.currentTimeMillis() - state.optLong("saved_at", 0) > STALE_MS;
    }

    /** "Consultado hace 2 min" is when the phone asked the PC; the client reports (Claude Code, Antigravity) can be much older and are named. */
    static String footer(JSONObject state) {
        String text = "Consultado " + age(state.optLong("saved_at", 0));
        JSONArray agents = state.optJSONArray("agents");
        String oldest = "";
        double oldestAt = 0;
        for (int i = 0; agents != null && i < agents.length(); i++) {
            JSONObject agent = agents.optJSONObject(i);
            double at = agent.optDouble("checked_at", 0);
            if (at > 0 && (oldestAt == 0 || at < oldestAt) && !reportAge(agent).isEmpty()) { oldestAt = at; oldest = reportAge(agent); }
        }
        return oldest.isEmpty() ? text : text + " · el dato más antiguo, de hace " + oldest;
    }

    static String description(JSONObject state) {
        if (state == null) return "Axx Agentes. Abre Axx para cargar tus planes.";
        StringBuilder out = new StringBuilder("Axx Agentes. ");
        boolean hidden = state.optBoolean("hidden", false);
        JSONArray agents = state.optJSONArray("agents");
        for (int i = 0; agents != null && i < agents.length(); i++) {
            JSONObject agent = agents.optJSONObject(i);
            out.append(NAMES[indexOf(PROVIDERS, agent.optString("provider"))]).append(": ").append(value(agent, hidden)).append(stale(state, agent) ? " (dato anterior). " : ". ");
        }
        return out.append(footer(state)).append(".").toString();
    }

    /** "en 3 h 20 min", "en 4 d": time until a window restarts, empty when unknown or already past. */
    static String countdown(JSONObject window) {
        if (window == null || !window.has("resets_at")) return "";
        long minutes = (long) (window.optDouble("resets_at") * 1000 - System.currentTimeMillis()) / 60_000L;
        if (minutes <= 0) return "";
        if (minutes < 60) return "en " + minutes + " min";
        if (minutes < 1440) return "en " + minutes / 60 + " h" + (minutes % 60 == 0 ? "" : " " + minutes % 60 + " min");
        return "en " + minutes / 1440 + " d" + (minutes % 1440 / 60 == 0 ? "" : " " + minutes % 1440 / 60 + " h");
    }

    /** The state chip of an agent: what the owner needs to know before trusting the numbers. */
    static String chip(JSONObject state, JSONObject agent, boolean hidden) {
        if (hidden) return "Oculto";
        String connection = agent.optString("connection", "unknown"), old = reportAge(agent);
        if ("disconnected".equals(connection)) return "Sin sesión";
        if ("unknown".equals(connection) && agent.optJSONArray("windows").length() == 0) return "Sin dato";
        if (stale(state, agent)) return old.isEmpty() ? "Dato anterior" : "Dato de hace " + old;
        return "En vivo";
    }

    /** Up to two windows that are still running, in the PC's order (5 hours, weekly...). */
    static java.util.List<JSONObject> liveWindows(JSONObject agent) {
        java.util.List<JSONObject> out = new java.util.ArrayList<>();
        JSONArray windows = agent == null ? null : agent.optJSONArray("windows");
        for (int i = 0; windows != null && i < windows.length() && out.size() < 2; i++) if (!finished(windows.optJSONObject(i))) out.add(windows.optJSONObject(i));
        return out;
    }

    private static String windowText(JSONObject window) {
        if (window.has("remaining_percent")) return window.optString("label", "Cuota") + " · " + Math.round(window.optDouble("remaining_percent")) + "%";
        return window.optString("label", "Cuota") + " · " + String.format(java.util.Locale.forLanguageTag("es"), "%,.0f", window.optDouble("remaining_amount"));
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int background = dark ? 0xFF151922 : 0xFFFFFFFF, ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75, track = dark ? 0xFF2D3544 : 0xFFE5E9F0;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(background);
        canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        float pad = 12 * density, footer = 16 * density * font, rowHeight = (height - 2 * pad - footer) / PROVIDERS.length;
        JSONArray agents = state == null ? null : state.optJSONArray("agents");
        boolean hidden = state != null && state.optBoolean("hidden", false);
        android.text.TextPaint words = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
        if (state == null || agents == null || agents.length() == 0) {
            words.setTextSize(13 * density * font);
            words.setColor(muted);
            canvas.drawText(TextUtils.ellipsize("Abre Axx para cargar tus planes", words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height / 2f, words);
            return bitmap;
        }
        boolean roomy = rowHeight >= 54 * density * font;   // two bars with their reset time; otherwise one compact line
        for (int slot = 0; slot < PROVIDERS.length; slot++) {
            JSONObject agent = null;
            for (int i = 0; i < agents.length(); i++) if (PROVIDERS[slot].equals(agents.optJSONObject(i).optString("provider"))) agent = agents.optJSONObject(i);
            float top = pad + slot * rowHeight, baseline = top + 13 * density * font;
            boolean old = agent == null || stale(state, agent);
            paint.setColor(COLORS[slot]);
            paint.setAlpha(old ? 130 : 255);
            canvas.drawCircle(pad + 4.5f * density, baseline - 4.5f * density * font, 4.5f * density, paint);
            paint.setAlpha(255);
            // header: name, plan, and the state chip on the right
            String chip = agent == null ? "Sin datos" : chip(state, agent, hidden);
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(11 * density * font);
            words.setColor(old ? muted : COLORS[slot]);
            float chipWidth = Math.min(words.measureText(chip), (width - 2 * pad) * 0.45f);
            canvas.drawText(TextUtils.ellipsize(chip, words, chipWidth, TextUtils.TruncateAt.END).toString(), width - pad - chipWidth, baseline, words);
            words.setTypeface(Typeface.DEFAULT_BOLD);
            words.setTextSize(13 * density * font);
            words.setColor(ink);
            String plan = agent != null && agent.has("plan") ? agent.optString("plan") : "";
            float nameRoom = width - 2 * pad - 16 * density - chipWidth - 8 * density;
            String name = TextUtils.ellipsize(NAMES[slot], words, Math.max(0, nameRoom), TextUtils.TruncateAt.END).toString();
            canvas.drawText(name, pad + 16 * density, baseline, words);
            float nameWidth = words.measureText(name);
            if (!plan.isEmpty() && nameRoom - nameWidth > 28 * density) {
                words.setTypeface(Typeface.DEFAULT);
                words.setTextSize(11 * density * font);
                words.setColor(muted);
                canvas.drawText(TextUtils.ellipsize(plan, words, nameRoom - nameWidth - 6 * density, TextUtils.TruncateAt.END).toString(), pad + 16 * density + nameWidth + 6 * density, baseline, words);
            }
            // windows
            java.util.List<JSONObject> live = hidden || agent == null ? new java.util.ArrayList<>() : liveWindows(agent);
            float lineTop = baseline + 4 * density;
            if (live.isEmpty()) {
                words.setTypeface(Typeface.DEFAULT);
                words.setTextSize(12 * density * font);
                words.setColor(muted);
                String note = agent == null ? "Sin datos" : value(agent, hidden);
                if (agent != null && !hidden && agent.optJSONArray("windows").length() == 0) note = "connected".equals(agent.optString("connection")) || "reachable".equals(agent.optString("connection")) ? "Sin cuota informada" : "Conecta su cliente en Axx del PC";
                canvas.drawText(TextUtils.ellipsize(note, words, width - 2 * pad - 16 * density, TextUtils.TruncateAt.END).toString(), pad + 16 * density, lineTop + 12 * density * font, words);
                continue;
            }
            int columns = roomy ? live.size() : 1;
            float gap = 10 * density, left = pad + 16 * density, columnWidth = (width - pad - left - gap * (columns - 1)) / columns;
            for (int k = 0; k < columns; k++) {
                JSONObject window = live.get(k);
                float x = left + k * (columnWidth + gap);
                words.setTypeface(Typeface.DEFAULT);
                words.setTextSize(11 * density * font);
                words.setColor(old ? muted : ink);
                canvas.drawText(TextUtils.ellipsize(windowText(window), words, columnWidth, TextUtils.TruncateAt.END).toString(), x, lineTop + 11 * density * font, words);
                float barTop = lineTop + 15 * density * font, barHeight = 5 * density;
                paint.setColor(track);
                canvas.drawRoundRect(new RectF(x, barTop, x + columnWidth, barTop + barHeight), barHeight / 2, barHeight / 2, paint);
                if (window.has("remaining_percent")) {
                    float fill = (float) (columnWidth * Math.max(0, Math.min(100, window.optDouble("remaining_percent"))) / 100.0);
                    paint.setColor(COLORS[slot]);
                    paint.setAlpha(old ? 130 : 255);
                    if (fill > 0) canvas.drawRoundRect(new RectF(x, barTop, x + Math.max(fill, barHeight), barTop + barHeight), barHeight / 2, barHeight / 2, paint);
                    paint.setAlpha(255);
                }
                String reset = countdown(window);
                if (roomy && !reset.isEmpty()) {
                    words.setTextSize(10 * density * font);
                    words.setColor(muted);
                    canvas.drawText(TextUtils.ellipsize("reinicia " + reset, words, columnWidth, TextUtils.TruncateAt.END).toString(), x, barTop + barHeight + 11 * density * font, words);
                }
            }
        }
        android.text.TextPaint small = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
        small.setTextSize(10 * density * font);
        small.setColor(muted);
        canvas.drawText(TextUtils.ellipsize(footer(state), small, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height - pad * 0.7f, small);
        return bitmap;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 160 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 160);
        float width = Math.max(120, widthDp) * density, height = Math.max(120, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = readState(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, description(state));
        // One tap refreshes the plans straight from the PC; it does not need the app.
        Intent refresh = new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "agents");
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, 16, refresh, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return views;
    }

    /** Pull the PC's current plans (the same /v1/widgets answer the app uses) and repaint. Keeps the privacy flag already stored. */
    static void refreshFromPc(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        JSONObject data = AxxPcClient.exchange(profile, "/v1/widgets?refresh=1", "GET", null).getJSONObject("data");
        JSONObject old = readState(context);
        boolean hidden = old != null && old.optBoolean("hidden", false);
        try { AxxStatusWidget.store(context, data, hidden); }   // the same answer also feeds "Axx · Ahora"; it never blocks the plans
        catch (Exception unusableStatus) { /* the agents below are independent */ }
        JSONObject payload = new JSONObject().put("version", 1).put("hidden", hidden).put("agents", data.getJSONArray("agents"));
        if (data.optJSONObject("omnis") != null) payload.put("omnis", data.optJSONObject("omnis"));
        if (data.optJSONObject("provider_usage") != null) payload.put("provider_usage", data.optJSONObject("provider_usage"));
        store(context, payload);
        AxxCenterWidget.storeFromBoard(context, data);
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.schedule(context, 5_000L); }

    @Override public void onDisabled(Context context) { AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS); }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id));
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);
        // The system also calls this every 30 minutes: keep the plans fresh without the app, quietly (the stored data is kept on failure).
        PendingResult pending = goAsync();
        Context app = context.getApplicationContext();
        new Thread(() -> {
            try { refreshFromPc(app); } catch (Exception ignored) { /* offline: the stored snapshot, marked with its age, stays */ }
            finally { pending.finish(); }
        }, "axx-agents-refresh").start();
    }

    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        manager.updateAppWidget(id, views(context, manager, id));
    }
}
