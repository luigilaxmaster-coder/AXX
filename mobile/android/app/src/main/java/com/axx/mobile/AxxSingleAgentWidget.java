package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.View;
import android.widget.RemoteViews;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Shared renderer for individual customizable home-screen agent widgets
 * (Codex, Claude Code, Antigravity, OMNIS). Reads only the allowlisted
 * snapshot in widgets-state.json and local presentation preferences.
 */
public abstract class AxxSingleAgentWidget extends AppWidgetProvider {
    private static final String PREFS = "axx_agent_widget_prefs";
    private static final int MAX_PIXELS = 800_000;
    private static final Class<?>[] CLASSES = {
        AxxCodexWidget.class, AxxClaudeWidget.class, AxxAntigravityWidget.class, AxxOmnisWidget.class
    };

    protected abstract String providerId();

    static String defaultName(String provider) {
        switch (provider) {
            case "codex": return "Codex";
            case "claude": return "Claude Code";
            case "antigravity": return "Antigravity";
            case "omnis": return "OMNIS";
            default: return provider;
        }
    }

    static String monogram(String provider) {
        switch (provider) {
            case "codex": return "CX";
            case "claude": return "CL";
            case "antigravity": return "AG";
            case "omnis": return "OM";
            default: return "AX";
        }
    }

    static int defaultColor(String provider) {
        switch (provider) {
            case "codex": return 0xFF10A37F;
            case "claude": return 0xFFD97757;
            case "antigravity": return 0xFF4285F4;
            case "omnis": return 0xFF8AD4FF;
            default: return 0xFF8AD4FF;
        }
    }

    static JSONObject prefsFor(Context context, String provider) {
        SharedPreferences sp = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String raw = sp.getString("agent:" + provider, null);
        JSONObject out = new JSONObject();
        try {
            if (raw != null) out = new JSONObject(raw);
        } catch (Exception ignored) {}
        return out;
    }

    static void savePrefs(Context context, JSONObject map) {
        if (map == null) return;
        SharedPreferences.Editor ed = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit();
        for (String provider : new String[]{"codex", "claude", "antigravity", "omnis"}) {
            JSONObject item = map.optJSONObject("agent:" + provider);
            if (item == null) item = map.optJSONObject(provider);
            if (item != null) ed.putString("agent:" + provider, item.toString());
        }
        ed.apply();
        refreshAll(context);
    }

    static int countAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return 0;
        int total = 0;
        for (Class<?> cls : CLASSES) total += manager.getAppWidgetIds(new ComponentName(context, cls)).length;
        return total;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        String[] idsProviders = {"codex", "claude", "antigravity", "omnis"};
        for (int i = 0; i < CLASSES.length; i++) {
            int[] ids = manager.getAppWidgetIds(new ComponentName(context, CLASSES[i]));
            for (int id : ids) manager.updateAppWidget(id, views(context, manager, id, idsProviders[i], i + 101));
        }
    }

    private static int accentColor(JSONObject prefs, String provider) {
        String hex = prefs.optString("color", "");
        if (hex.matches("#[0-9a-fA-F]{6}")) {
            try { return Color.parseColor(hex); } catch (Exception ignored) {}
        }
        return defaultColor(provider);
    }

    static Bitmap render(Context context, String provider, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int bg = dark ? 0xFF151922 : 0xFFFFFFFF;
        int ink = dark ? 0xFFEDF0F6 : 0xFF202127;
        int muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        int track = dark ? 0xFF2D3544 : 0xFFE5E9F0;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));

        JSONObject prefs = prefsFor(context, provider);
        int accent = accentColor(prefs, provider);
        String densityMode = prefs.optString("density", "regular");
        boolean showPlan = prefs.optBoolean("showPlan", true);
        boolean showReset = prefs.optBoolean("showReset", true);
        boolean showAge = prefs.optBoolean("showAge", true);

        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(bg);
        canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);

        // Left signature accent stripe
        paint.setColor(accent);
        canvas.drawRoundRect(new RectF(4 * density, 14 * density, 7.5f * density, height - 14 * density), 2 * density, 2 * density, paint);

        float pad = 14 * density;
        android.text.TextPaint words = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);

        // Monogram badge
        float badgeSize = 24 * density;
        paint.setColor(accent);
        paint.setAlpha(dark ? 48 : 34);
        canvas.drawRoundRect(new RectF(pad, pad, pad + badgeSize, pad + badgeSize), 8 * density, 8 * density, paint);
        paint.setAlpha(255);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(10.5f * density * font);
        words.setColor(accent);
        String mono = monogram(provider);
        float monoW = words.measureText(mono);
        canvas.drawText(mono, pad + (badgeSize - monoW) / 2f, pad + badgeSize * 0.68f, words);

        boolean hidden = state != null && state.optBoolean("hidden", false);
        JSONObject agent = null;
        if (!"omnis".equals(provider) && state != null) {
            JSONArray agents = state.optJSONArray("agents");
            for (int i = 0; agents != null && i < agents.length(); i++) {
                if (provider.equals(agents.optJSONObject(i).optString("provider"))) {
                    agent = agents.optJSONObject(i);
                    break;
                }
            }
        }
        JSONObject omnis = "omnis".equals(provider) && state != null ? state.optJSONObject("omnis") : null;

        // Status chip on top right
        String chipText;
        boolean isOld = state == null || (agent != null && (agent.optBoolean("stale", false) || System.currentTimeMillis() - state.optLong("saved_at", 0) > 20L * 60_000L));
        if (hidden) chipText = "Oculto";
        else if (state == null) chipText = "Sin datos";
        else if ("omnis".equals(provider)) {
            chipText = omnis != null && "available".equals(omnis.optString("state"))
                ? (omnis.optBoolean("autopilot") ? "Autopilot" : omnis.optBoolean("supervisor") ? "Supervisor" : "Listo")
                : "Sin datos";
        } else if (agent == null) chipText = "Sin datos";
        else chipText = AxxAgentsWidget.chip(state, agent, false);

        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(10 * density * font);
        words.setColor(isOld ? muted : accent);
        float chipW = Math.min(words.measureText(chipText), (width - 2 * pad) * 0.4f);
        canvas.drawText(TextUtils.ellipsize(chipText, words, chipW, TextUtils.TruncateAt.END).toString(), width - pad - chipW, pad + 16 * density * font, words);

        // Agent name + optional plan
        float titleX = pad + badgeSize + 8 * density;
        float titleRoom = width - titleX - pad - chipW - 8 * density;
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(14 * density * font);
        words.setColor(ink);
        canvas.drawText(TextUtils.ellipsize(defaultName(provider), words, Math.max(10, titleRoom), TextUtils.TruncateAt.END).toString(), titleX, pad + 15 * density * font, words);

        float contentTop = pad + badgeSize + 10 * density;
        if (showPlan && !"compact".equals(densityMode)) {
            String sub = "";
            if ("omnis".equals(provider) && omnis != null && !hidden) {
                sub = "Perfil " + omnis.optString("profile", "ahorro");
            } else if (agent != null && agent.has("plan") && !hidden) {
                sub = "Plan " + agent.optString("plan");
            }
            if (!sub.isEmpty()) {
                words.setTypeface(Typeface.DEFAULT);
                words.setTextSize(11 * density * font);
                words.setColor(muted);
                canvas.drawText(TextUtils.ellipsize(sub, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, contentTop + 4 * density, words);
                contentTop += 16 * density * font;
            }
        }

        float footerSpace = showAge ? 18 * density * font : 8 * density;
        if (state == null || hidden) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(12 * density * font);
            words.setColor(muted);
            canvas.drawText(hidden ? "Oculto por privacidad" : "Abre Axx para cargar datos", pad, contentTop + 14 * density * font, words);
        } else if ("omnis".equals(provider)) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(12 * density * font);
            words.setColor(ink);
            if (omnis == null || !"available".equals(omnis.optString("state"))) {
                words.setColor(muted);
                canvas.drawText("Esperando estado de OMNIS en la PC", pad, contentTop + 14 * density * font, words);
            } else {
                int missions = omnis.optInt("active_missions", 0);
                String line1 = missions > 0 ? missions + " misiones activas" : "En reposo · 0 misiones";
                String line2 = "Supervisor: " + (omnis.optBoolean("supervisor") ? "activo" : "inactivo")
                    + " · Autopilot: " + (omnis.optBoolean("autopilot") ? "activo" : "reposo");
                canvas.drawText(TextUtils.ellipsize(line1, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, contentTop + 12 * density * font, words);
                if (!"compact".equals(densityMode)) {
                    words.setTextSize(11 * density * font);
                    words.setColor(muted);
                    canvas.drawText(TextUtils.ellipsize(line2, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, contentTop + 28 * density * font, words);
                }
            }
        } else {
            java.util.List<JSONObject> live = agent == null ? new java.util.ArrayList<>() : AxxAgentsWidget.liveWindows(agent);
            if (live.isEmpty()) {
                words.setTypeface(Typeface.DEFAULT);
                words.setTextSize(12 * density * font);
                words.setColor(muted);
                String note = agent == null ? "Sin datos del agente" : "Sin cuota numérica informada";
                canvas.drawText(TextUtils.ellipsize(note, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, contentTop + 14 * density * font, words);
            } else {
                int maxBars = "compact".equals(densityMode) ? 1 : Math.min(2, live.size());
                float availH = Math.max(24 * density, height - contentTop - footerSpace);
                float rowH = availH / maxBars;
                for (int k = 0; k < maxBars; k++) {
                    JSONObject w = live.get(k);
                    float y = contentTop + k * rowH;
                    String label = w.optString("label", "Cuota");
                    String val = w.has("remaining_percent")
                        ? Math.round(w.optDouble("remaining_percent")) + "%"
                        : String.format(java.util.Locale.forLanguageTag("es"), "%,.0f", w.optDouble("remaining_amount"));
                    words.setTypeface(Typeface.DEFAULT);
                    words.setTextSize(11.5f * density * font);
                    words.setColor(ink);
                    float valW = words.measureText(val);
                    canvas.drawText(TextUtils.ellipsize(label, words, width - 2 * pad - valW - 8 * density, TextUtils.TruncateAt.END).toString(), pad, y + 11 * density * font, words);
                    words.setTypeface(Typeface.DEFAULT_BOLD);
                    words.setColor(isOld ? muted : accent);
                    canvas.drawText(val, width - pad - valW, y + 11 * density * font, words);

                    float barTop = y + 16 * density * font, barH = 6 * density;
                    paint.setColor(track);
                    canvas.drawRoundRect(new RectF(pad, barTop, width - pad, barTop + barH), barH / 2, barH / 2, paint);
                    if (w.has("remaining_percent")) {
                        float fill = (float) ((width - 2 * pad) * Math.max(0, Math.min(100, w.optDouble("remaining_percent"))) / 100.0);
                        paint.setColor(accent);
                        paint.setAlpha(isOld ? 130 : 255);
                        if (fill > 0) canvas.drawRoundRect(new RectF(pad, barTop, pad + Math.max(fill, barH), barTop + barH), barH / 2, barH / 2, paint);
                        paint.setAlpha(255);
                    }
                    if (showReset && !"compact".equals(densityMode)) {
                        String reset = AxxAgentsWidget.countdown(w);
                        if (!reset.isEmpty()) {
                            words.setTypeface(Typeface.DEFAULT);
                            words.setTextSize(10 * density * font);
                            words.setColor(muted);
                            canvas.drawText("Reinicia " + reset, pad, barTop + barH + 11 * density * font, words);
                        }
                    }
                }
            }
        }

        if (showAge && state != null) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(10 * density * font);
            words.setColor(muted);
            String ageText = "Actualizado " + AxxAgentsWidget.age(state.optLong("saved_at", 0));
            canvas.drawText(TextUtils.ellipsize(ageText, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height - pad * 0.65f, words);
        }
        return bitmap;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id, String provider, int requestCode) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 200 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 200);
        int heightDp = options == null ? 130 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 130);
        float width = Math.max(120, widthDp) * density, height = Math.max(100, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxAgentsWidget.readState(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, provider, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, "Axx · " + defaultName(provider));
        Intent refresh = new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "agents");
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, requestCode, refresh, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return views;
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.schedule(context, 5_000L); }

    @Override public void onDisabled(Context context) { AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS); }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        String provider = providerId();
        int code = 100 + Math.abs(provider.hashCode() % 50);
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id, provider, code));
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);
    }

    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        String provider = providerId();
        manager.updateAppWidget(id, views(context, manager, id, provider, 100 + Math.abs(provider.hashCode() % 50)));
    }
}
