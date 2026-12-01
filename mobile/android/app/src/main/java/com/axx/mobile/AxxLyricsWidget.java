package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.widget.RemoteViews;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * "Axx · Letra": the synchronized lyric of what plays on the PC, as the Notch shows it. The PC looks the lyric up (only while the
 * owner's Notch lyrics switch is on and never under its privacy curtain) and the phone only receives the lines. It is off until
 * the owner turns it on in the app, holds only the current song in private storage, and shows the line being sung with the ones
 * around it. A widget cannot animate, so while the phone is awake it repaints itself shortly before each line changes; with the
 * screen off it stops, and a tap (or the next 10-minute refresh) starts it again.
 */
public class AxxLyricsWidget extends AppWidgetProvider {
    private static final String PREFS = "axx_lyrics", ENABLED = "enabled";
    static final int ACCENT = 0xFF7C5CFF, MAX_PIXELS = 700_000;

    static boolean enabled(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(ENABLED, false);
    }

    static void setEnabled(Context context, boolean value) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(ENABLED, value).apply();
        if (!value) AxxLyricsStore.clear(context);
        refreshAll(context);
        AxxRefreshReceiver.scheduleLyrics(context, value ? 500L : AxxRefreshReceiver.TICK_MS);
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxLyricsWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxLyricsWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
    }

    /** Ask the PC for the current lyric (it answers without the lines when this phone already holds them) and keep it. */
    static JSONObject fetch(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        JSONObject held = AxxLyricsStore.read(context);
        String key = held == null ? "" : held.optString("track_key", "");
        String path = "/v1/lyrics" + (key.matches("[0-9a-f]{16}") && held.optJSONArray("lines") != null && held.optJSONArray("lines").length() > 0 ? "?have=" + key : "");
        JSONObject next;
        try {
            next = AxxLyricsStore.merge(AxxPcClient.exchange(profile, path, "GET", null).getJSONObject("data"), held, System.currentTimeMillis());
        } catch (IllegalStateException lostLines) {   // the PC said "same" but this phone lost the lines: ask again for everything
            next = AxxLyricsStore.merge(AxxPcClient.exchange(profile, "/v1/lyrics", "GET", null).getJSONObject("data"), null, System.currentTimeMillis());
        }
        AxxLyricsStore.write(context, next);
        return next;
    }

    // ---- rendering ----

    private static String message(Context context, JSONObject state) {
        if (!enabled(context)) return "Letras desactivadas. Actívalas en Axx Mobile › Tus widgets.";
        JSONObject agents = AxxAgentsWidget.readState(context);
        if (agents != null && agents.optBoolean("hidden", false)) return "Letra oculta por tu ajuste de privacidad.";
        if (state == null) return "Toca para pedir la letra a tu PC.";
        switch (state.optString("state")) {
            case "plain": return "Solo hay una letra sin sincronizar; no se muestra.";
            case "missing": return "No hay letra sincronizada para esta canción.";
            case "instrumental": return "Tema instrumental.";
            case "busy": return "Buscando la letra…";
            case "no_media": return "No suena nada en tu PC.";
            case "hidden": return "Oculto por la privacidad del Notch.";
            case "disabled": return "Activa «Buscar letras automáticamente» en el Notch de la PC.";
            case "metadata_required": return "La canción no informa su artista.";
            case "unavailable": return "No se pudo consultar la letra.";
            default: return null;
        }
    }

    static String description(Context context, JSONObject state) {
        String message = message(context, state);
        if (message != null) return "Axx · Letra. " + message;
        JSONArray lines = state.optJSONArray("lines");
        int index = AxxLyricsStore.indexAt(lines, AxxLyricsStore.positionNow(state, System.currentTimeMillis()));
        return "Axx · Letra. " + state.optString("title") + ", " + state.optString("artist") + ". " + (index >= 0 ? lines.optJSONArray(index).optString(1) : "");
    }

    private static StaticLayout wrap(String text, TextPaint paint, int width, int maxLines) {
        return StaticLayout.Builder.obtain(text, 0, text.length(), paint, Math.max(10, width)).setMaxLines(maxLines).setEllipsize(TextUtils.TruncateAt.END)
            .setAlignment(Layout.Alignment.ALIGN_CENTER).build();
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) { return render(context, state, width, height, true); }

    /** `surface` false when the widget's own layout already paints the rounded background. */
    static Bitmap render(Context context, JSONObject state, int width, int height, boolean surface) {
        boolean dark = AxxWidgetTheme.dark(context);
        int background = dark ? 0xFF151922 : 0xFFFFFFFF, ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        if (surface) {
            paint.setColor(background);
            canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        }
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 14 * density, room = width - 2 * pad;
        String message = message(context, state);
        if (message != null) {
            words.setTextSize(14 * density * font);
            words.setColor(muted);
            StaticLayout layout = wrap(message, words, (int) room, 4);
            canvas.save(); canvas.translate(pad, (height - layout.getHeight()) / 2f); layout.draw(canvas); canvas.restore();
            return bitmap;
        }
        JSONArray lines = state.optJSONArray("lines");
        int index = AxxLyricsStore.indexAt(lines, AxxLyricsStore.positionNow(state, System.currentTimeMillis()));
        // header: the song, small
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(11 * density * font);
        words.setColor(muted);
        String head = state.optString("title") + " · " + state.optString("artist");
        canvas.drawText(TextUtils.ellipsize(head, words, room, TextUtils.TruncateAt.END).toString(), pad, pad + 10 * density * font, words);
        float top = pad + 20 * density * font, bottom = height - pad, available = bottom - top;
        String previous = index >= 1 ? lines.optJSONArray(index - 1).optString(1) : "", current = index >= 0 ? lines.optJSONArray(index).optString(1) : "♪",
            next1 = index + 1 < lines.length() ? lines.optJSONArray(index + 1).optString(1) : "", next2 = index + 2 < lines.length() ? lines.optJSONArray(index + 2).optString(1) : "";
        if (current.isEmpty()) current = "♪";
        // the current line is as large as fits; the others are small context
        TextPaint big = new TextPaint(Paint.ANTI_ALIAS_FLAG), side = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        big.setTypeface(Typeface.DEFAULT_BOLD);
        big.setColor(ACCENT);
        side.setTextSize(13 * density * font);
        StaticLayout up = previous.isEmpty() ? null : wrap(previous, withColor(side, muted, 0.55f), (int) room, 1);
        StaticLayout down1 = next1.isEmpty() ? null : wrap(next1, withColor(side, ink, 0.8f), (int) room, 2);
        StaticLayout down2 = next2.isEmpty() ? null : wrap(next2, withColor(side, muted, 0.6f), (int) room, 1);
        float gap = 6 * density, context2 = (up == null ? 0 : up.getHeight() + gap) + (down1 == null ? 0 : down1.getHeight() + gap) + (down2 == null ? 0 : down2.getHeight() + gap);
        StaticLayout main = null;
        for (float size = 22; size >= 13; size -= 1) {
            big.setTextSize(size * density * font);
            main = wrap(current, big, (int) room, 4);
            if (main.getHeight() + context2 <= available) break;
        }
        float total = main.getHeight() + context2, y = top + Math.max(0, (available - total) / 2f);
        if (up != null) { canvas.save(); canvas.translate(pad, y); up.draw(canvas); canvas.restore(); y += up.getHeight() + gap; }
        canvas.save(); canvas.translate(pad, y); main.draw(canvas); canvas.restore(); y += main.getHeight() + gap;
        if (down1 != null) { canvas.save(); canvas.translate(pad, y); down1.draw(canvas); canvas.restore(); y += down1.getHeight() + gap; }
        if (down2 != null) { canvas.save(); canvas.translate(pad, y); down2.draw(canvas); canvas.restore(); }
        return bitmap;
    }

    private static TextPaint withColor(TextPaint base, int color, float alpha) {
        TextPaint copy = new TextPaint(base);
        copy.setColor(color);
        copy.setAlpha(Math.round(255 * alpha));
        return copy;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 160 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 160);
        float width = Math.max(150, widthDp) * density, height = Math.max(60, heightDp - 52) * density;   // the key row takes the rest
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxLyricsStore.read(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_lyrics_widget);
        views.setImageViewBitmap(R.id.lyr_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink), false));
        views.setContentDescription(R.id.lyr_image, description(context, state));
        // the image and ↻ ask the PC again (and restart the self-repaint); "Cambiar estilo" opens the app's Motion Studio
        PendingIntent refresh = PendingIntent.getBroadcast(context, 72, new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION)
            .putExtra(AxxRefreshReceiver.EXTRA_WHAT, "lyrics"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.lyr_image, refresh);
        views.setOnClickPendingIntent(R.id.lyr_sync, refresh);
        views.setOnClickPendingIntent(R.id.lyr_style, PendingIntent.getActivity(context, 73, new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN)
            .putExtra(AxxShortcutWidget.EXTRA_TARGET, "lyrics-style").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        AxxWidgetTheme.style(context, views, new int[]{R.id.lyr_sync}, new int[]{R.id.lyr_style});
        return views;
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.scheduleLyrics(context, 800L); }

    @Override public void onDisabled(Context context) { AxxRefreshReceiver.scheduleLyrics(context, AxxRefreshReceiver.TICK_MS); }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id));
        AxxRefreshReceiver.scheduleLyrics(context, 1000L);
    }

    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        manager.updateAppWidget(id, views(context, manager, id));
    }
}
