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
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.AtomicFile;
import android.view.View;
import android.widget.RemoteViews;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * "Axx · Ahora": what is going on at the PC at a glance. Which PC, what is playing (the Notch's music), whether Telegram is on and
 * how many approvals wait. It is filled from the same /v1/widgets answer the agents widget reads, so it costs no extra request.
 * Tapping it refreshes; the song is whatever the PC last reported, shown with its age, never invented.
 */
public class AxxStatusWidget extends AppWidgetProvider {
    static final String STATE_FILE = "status-state.json";
    private static final String[] MEDIA = {"playing", "paused", "idle", "hidden", "unavailable"};
    private static final String[] TELEGRAM = {"on", "off", "not_configured", "unavailable"};
    private static final int PLAYING = 0xFF1DB954, WAITING = 0xFFE0A83A, MAX_PIXELS = 700_000;
    private static final long STALE_MS = 20L * 60_000L;

    private static String text(JSONObject source, String key, int max) {
        if (source == null || source.isNull(key)) return null;
        String value = source.optString(key, null);
        if (value == null || value.trim().isEmpty() || value.length() > max) return null;
        for (int i = 0; i < value.length(); i++) if (Character.isISOControl(value.charAt(i))) return null;
        return value.trim();
    }

    private static String oneOf(String[] values, String value, String fallback) {
        for (String candidate : values) if (candidate.equals(value)) return candidate;
        return fallback;
    }

    /** From a /v1/widgets answer; everything is re-validated field by field. */
    static JSONObject sanitize(JSONObject data, boolean hidden) throws JSONException {
        JSONObject media = data.optJSONObject("media"), telegram = data.optJSONObject("telegram"), approvals = data.optJSONObject("approvals");
        JSONObject clean = new JSONObject().put("version", 1).put("hidden", hidden)
            .put("media_state", oneOf(MEDIA, media == null ? "" : media.optString("state", ""), "unavailable"))
            .put("telegram", oneOf(TELEGRAM, telegram == null ? "" : telegram.optString("state", ""), "unavailable"))
            .put("approvals", Math.max(0, Math.min(99, approvals == null ? 0 : approvals.optInt("pending", 0))))
            .put("tg_account", telegram != null && telegram.optBoolean("account_enabled", false)).put("tg_bot", telegram != null && telegram.optBoolean("bot_enabled", false))
            .put("tg_worker", telegram != null && telegram.optBoolean("worker_running", false)).put("tg_messages", telegram != null && telegram.optBoolean("messages_admitted", false));
        // Titles stay in the private app file (like the agents' balances); the privacy flag only decides what is painted.
        String pc = text(data, "pc_name", 80), title = text(media, "title", 120), app = text(media, "app", 80);
        if (pc != null) clean.put("pc_name", pc);
        if (title != null) clean.put("title", title);
        if (app != null) clean.put("app", app);
        return clean;
    }

    /** The stored file back into the shape of a /v1/widgets answer, so every read goes through {@link #sanitize} again. */
    private static JSONObject toData(JSONObject raw) throws JSONException {
        return new JSONObject().put("pc_name", raw.opt("pc_name")).put("media", new JSONObject().put("state", raw.optString("media_state"))
            .put("title", raw.opt("title")).put("app", raw.opt("app")))
            .put("telegram", new JSONObject().put("state", raw.optString("telegram")).put("account_enabled", raw.optBoolean("tg_account")).put("bot_enabled", raw.optBoolean("tg_bot"))
                .put("worker_running", raw.optBoolean("tg_worker")).put("messages_admitted", raw.optBoolean("tg_messages")))
            .put("approvals", new JSONObject().put("pending", raw.optInt("approvals")));
    }

    static JSONObject read(Context context) {
        try {
            JSONObject raw = new JSONObject(new String(new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).readFully(), StandardCharsets.UTF_8));
            if (raw.optInt("version", 0) != 1) return null;
            return sanitize(toData(raw), raw.optBoolean("hidden", false)).put("saved_at", raw.optLong("saved_at", 0));
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    static void store(Context context, JSONObject data, boolean hidden) throws Exception {
        JSONObject state = sanitize(data, hidden).put("saved_at", System.currentTimeMillis());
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

    /** The privacy switch in the app changes what is painted at once, without waiting for the next fetch. */
    static void applyHidden(Context context, boolean hidden) {
        JSONObject state = read(context);
        if (state == null || state.optBoolean("hidden", false) == hidden) return;
        try {
            JSONObject data = toData(state);
            JSONObject next = sanitize(data, hidden).put("saved_at", state.optLong("saved_at", 0));
            AtomicFile file = new AtomicFile(new File(context.getFilesDir(), STATE_FILE));
            FileOutputStream output = file.startWrite();
            output.write(next.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception ignored) { /* the next fetch rewrites it with the flag */ }
        refreshAll(context);
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).delete();
        refreshAll(context);
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxStatusWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxStatusWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
        AxxTelegramWidget.refreshAll(context);   // the same stored answer feeds the Telegram and the music widgets
        AxxMediaWidget.refreshAll(context);
    }

    private static String age(long savedAt) {
        long minutes = Math.max(0, (System.currentTimeMillis() - savedAt) / 60_000L);
        return minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : minutes < 1440 ? "hace " + Math.round(minutes / 60.0) + " h" : "hace " + Math.round(minutes / 1440.0) + " d";
    }

    static String music(JSONObject state) {
        if (state.optBoolean("hidden", false)) return "Música oculta";
        String title = state.optString("title", "");
        switch (state.optString("media_state")) {
            case "playing": return "Suena: " + title;
            case "paused": return "En pausa: " + title;
            case "idle": return "Nada sonando";
            default: return "Música no disponible";
        }
    }

    static String telegram(JSONObject state) {
        switch (state.optString("telegram")) {
            case "on": return "Telegram activo";
            case "off": return "Telegram apagado";
            case "not_configured": return "Telegram sin configurar";
            default: return "Telegram no disponible";
        }
    }

    static String approvals(JSONObject state) {
        int n = state.optInt("approvals");
        return n == 0 ? "Sin aprobaciones pendientes" : n == 1 ? "1 aprobación pendiente" : n + " aprobaciones pendientes";
    }

    static String description(JSONObject state) {
        if (state == null) return "Axx · Ahora. Abre Axx para cargar el estado de tu PC.";
        return "Axx · Ahora. " + state.optString("pc_name", "Tu PC") + ". " + music(state) + ". " + telegram(state) + ". " + approvals(state) + ". Actualizado " + age(state.optLong("saved_at", 0)) + ".";
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int background = dark ? 0xFF151922 : 0xFFFFFFFF, ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(background);
        canvas.drawRoundRect(0, 0, width, height, 22 * density, 22 * density, paint);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 12 * density, room = width - 2 * pad - 16 * density;
        if (state == null) {
            words.setTextSize(13 * density * font);
            words.setColor(muted);
            canvas.drawText(TextUtils.ellipsize("Abre Axx para cargar el estado de tu PC", words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height / 2f, words);
            return bitmap;
        }
        boolean old = System.currentTimeMillis() - state.optLong("saved_at", 0) > STALE_MS;
        float rows = 4, rowH = (height - 2 * pad - 14 * density * font) / rows, baseline = pad + 14 * density * font;
        String[] lines = {state.optString("pc_name", "Tu PC"), music(state), telegram(state), approvals(state)};
        boolean playing = "playing".equals(state.optString("media_state")) && !state.optBoolean("hidden", false);
        int[] dots = {old ? muted : 0xFF4285F4, playing ? PLAYING : muted, "on".equals(state.optString("telegram")) ? 0xFF29A8E0 : muted, state.optInt("approvals") > 0 ? WAITING : muted};
        for (int i = 0; i < 4; i++) {
            paint.setColor(dots[i]);
            paint.setAlpha(old ? 130 : 255);
            canvas.drawCircle(pad + 4.5f * density, baseline + i * rowH - 4.5f * density * font, 4.5f * density, paint);
            paint.setAlpha(255);
            words.setTypeface(i == 0 ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            words.setTextSize((i == 0 ? 14 : 13) * density * font);
            words.setColor(i == 0 || (i == 3 && state.optInt("approvals") > 0) ? ink : old ? muted : ink);
            canvas.drawText(TextUtils.ellipsize(lines[i], words, room, TextUtils.TruncateAt.END).toString(), pad + 16 * density, baseline + i * rowH, words);
        }
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(10 * density * font);
        words.setColor(muted);
        canvas.drawText("Actualizado " + age(state.optLong("saved_at", 0)) + (old ? " · dato anterior" : ""), pad, height - pad * 0.7f, words);
        return bitmap;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 130 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 130);
        float width = Math.max(150, widthDp) * density, height = Math.max(100, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = read(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, description(state));
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, 19,
            new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "agents"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return views;
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.schedule(context, 5_000L); }

    @Override public void onDisabled(Context context) { AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS); }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id));
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);
    }

    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        manager.updateAppWidget(id, views(context, manager, id));
    }
}
