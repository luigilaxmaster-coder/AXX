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
import android.view.View;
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

    /** Session events and explicit lookup completions repaint; they never start a lookup. */
    static void onLocalSessionChanged(Context context) {
        if (!AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context)) || !enabled(context) || count(context) == 0) return;
        refreshAll(context);
        AxxRefreshReceiver.scheduleLyrics(context, 500L);
    }

    /** Ask the PC for the current lyric (it answers without the lines when this phone already holds them) and keep it. */
    static JSONObject fetch(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        JSONObject held = AxxLyricsStore.read(context);
        String key = held == null ? "" : held.optString("track_key", "");
        String path = "/v1/lyrics" + (key.matches("[0-9a-f]{16}") && held.optJSONArray("lines") != null && held.optJSONArray("lines").length() > 0 ? "?have=" + key : "");
        JSONObject next;
        long sent = System.currentTimeMillis();
        try {
            JSONObject answer = AxxPcClient.exchange(profile, path, "GET", null).getJSONObject("data");
            next = AxxLyricsStore.merge(answer, held, sent + (System.currentTimeMillis() - sent) / 2);   // the PC read the position half a round trip ago, not now
        } catch (IllegalStateException lostLines) {   // the PC said "same" but this phone lost the lines: ask again for everything
            sent = System.currentTimeMillis();
            JSONObject answer = AxxPcClient.exchange(profile, "/v1/lyrics", "GET", null).getJSONObject("data");
            next = AxxLyricsStore.merge(answer, null, sent + (System.currentTimeMillis() - sent) / 2);
        }
        AxxLyricsStore.write(context, next);
        return next;
    }

    // ---- rendering ----

    private static String message(Context context, JSONObject state) {
        if (!enabled(context)) return "Letras desactivadas. Actívalas en Axx Mobile › Tus widgets.";
        JSONObject agents = AxxAgentsWidget.readState(context);
        if (agents != null && agents.optBoolean("hidden", false)) return "Letra oculta por tu ajuste de privacidad.";
        if (state == null) return AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))
            ? "Consulta la letra en Axx Mobile." : "Toca para pedir la letra a tu PC.";
        switch (state.optString("state")) {
            case "permission_required": return "Activa el acceso multimedia para ver la letra del teléfono.";
            case "no_session": return "Spotify no tiene una sesión disponible.";
            case "lookup_required": return "Consulta esta letra en Axx Mobile.";
            case "stale": return "Letra anterior. Vuelve a consultarla en Axx Mobile.";
            case "position_unknown": return "Spotify no informa la posición de reproducción.";
            case "rate_limited": return "Espera antes de volver a consultar la letra.";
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
        int index = AxxLyricsStore.indexAt(lines, AxxLyricsStore.positionShown(state, System.currentTimeMillis()));
        return "Axx · Letra. " + state.optString("title") + ", " + state.optString("artist") + ". " + (index >= 0 ? lines.optJSONArray(index).optString(1) : "");
    }

    private static StaticLayout wrap(String text, TextPaint paint, int width, int maxLines) {
        return StaticLayout.Builder.obtain(text, 0, text.length(), paint, Math.max(10, width)).setMaxLines(maxLines).setEllipsize(TextUtils.TruncateAt.END)
            .setAlignment(Layout.Alignment.ALIGN_CENTER).build();
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) { return render(context, state, width, height, true); }

    private static int colourOf(JSONObject palette, String key, int fallback) {
        try { return palette == null ? fallback : android.graphics.Color.parseColor(palette.optString(key, "")); } catch (IllegalArgumentException invalid) { return fallback; }
    }

    private static Typeface face(JSONObject look, boolean bold) {
        String font = look == null ? "system" : look.optString("font", "system");
        int style = bold || (look != null && look.optDouble("weight", 700) >= 600) ? Typeface.BOLD : Typeface.NORMAL;
        return Typeface.create("serif".equals(font) ? Typeface.SERIF : "mono".equals(font) ? Typeface.MONOSPACE : Typeface.SANS_SERIF, style);
    }

    private static int hex(String value, int fallback) {
        try { return android.graphics.Color.parseColor(value); } catch (IllegalArgumentException | NullPointerException invalid) { return fallback; }
    }

    private static int alpha(int colour, int a) { return (colour & 0x00FFFFFF) | (Math.max(0, Math.min(255, a)) << 24); }

    private static boolean lightSurface(int colour) { return android.graphics.Color.luminance(colour) > 0.5f; }

    /** Two soft colour fields and a vignette behind the words (the same look as the app's stage), clipped to the widget's rounded corners. */
    private static void backdrop(Canvas canvas, int width, int height, int background, int glow, int echo) {
        boolean light = lightSurface(background);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        float r = Math.max(width, height);
        p.setShader(new android.graphics.RadialGradient(width * 0.18f, height * 0.12f, r * 0.75f, alpha(glow, light ? 40 : 76), alpha(glow, 0), android.graphics.Shader.TileMode.CLAMP));
        canvas.drawRect(0, 0, width, height, p);
        p.setShader(new android.graphics.RadialGradient(width * 0.86f, height * 0.92f, r * 0.7f, alpha(echo, light ? 30 : 60), alpha(echo, 0), android.graphics.Shader.TileMode.CLAMP));
        canvas.drawRect(0, 0, width, height, p);
        if (!light) {
            p.setShader(new android.graphics.RadialGradient(width / 2f, height / 2f, r * 0.85f, new int[]{0x00000000, 0x00000000, 0x73000000}, new float[]{0f, 0.4f, 1f}, android.graphics.Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, width, height, p);
        }
    }

    /** The finished composition of the current phrase, in the style the owner chose in the app's Motion Studio (a poster: a widget cannot animate). */
    private static boolean poster(Canvas canvas, JSONObject look, JSONObject chunk, int width, int height, float density, int ink, int dim, int accent, int background, int glow) {
        double bw = look.optDouble("W", 320), bh = look.optDouble("H", 190);
        float pad = 8 * density, scale = (float) Math.min((width - 2 * pad) / bw, (height - 2 * pad) / bh), ox = (float) ((width - bw * scale) / 2), oy = (float) ((height - bh * scale) / 2);
        Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
        JSONArray deco = chunk.optJSONArray("d");
        for (int i = 0; deco != null && i < deco.length(); i++) {                       // structure first: rules, bars and frames sit behind the words
            JSONObject shape = deco.optJSONObject(i);
            line.setColor(hex(shape.optString("c"), dim));
            line.setAlpha(Math.round(255 * (float) shape.optDouble("a", 1)));
            float x1 = ox + (float) shape.optDouble("x1") * scale, y1 = oy + (float) shape.optDouble("y1") * scale, x2 = ox + (float) shape.optDouble("x2") * scale, y2 = oy + (float) shape.optDouble("y2") * scale;
            switch (shape.optString("k")) {
                case "bar": line.setStyle(Paint.Style.FILL); canvas.drawRect(x1, y1, x2, y2, line); break;
                case "frame": line.setStyle(Paint.Style.STROKE); line.setStrokeWidth(Math.max(1f, (float) shape.optDouble("w", 3) * scale)); canvas.drawRect(x1, y1, x2, y2, line); break;
                default: line.setStyle(Paint.Style.STROKE); line.setStrokeWidth(Math.max(1f, (float) shape.optDouble("w", 1) * scale * 0.8f)); canvas.drawLine(x1, y1, x2, y2, line);
            }
        }
        JSONArray words = chunk.optJSONArray("words");
        TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTypeface(face(look, false));
        for (int i = 0; i < words.length(); i++) {
            JSONObject w = words.optJSONObject(i);
            float size = Math.max(6f, (float) (w.optDouble("p") * scale)), cx = ox + (float) ((w.optDouble("x") + w.optDouble("w") / 2) * scale), cy = oy + (float) ((w.optDouble("y") + w.optDouble("h") / 2) * scale);
            paint.setTextSize(size);
            boolean active = w.optInt("a") == 1, outline = w.optInt("o") == 1;
            String block = w.optString("b", "");
            canvas.save();
            canvas.translate(cx, cy);
            canvas.rotate((float) w.optDouble("r"));
            if (!block.isEmpty()) {                                                      // a solid block with the word knocked out of it
                Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
                fill.setColor(hex(block, accent));
                float hw = (float) (w.optDouble("w") * scale) / 2 + size * 0.12f, hh = (float) (w.optDouble("h") * scale) / 2 + size * 0.04f;
                canvas.drawRect(-hw, -hh, hw, hh, fill);
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(background);
            } else if (outline) {
                paint.setStyle(Paint.Style.STROKE);
                paint.setStrokeWidth(Math.max(1f, size * 0.035f));
                paint.setColor(active ? accent : ink);
            } else {
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(active ? accent : ink);
                if (!active && i < words.length() - 3) paint.setAlpha(190);
                if (active && !lightSurface(background)) paint.setShadowLayer(size * 0.35f, 0, 0, glow);   // the word being sung glows
            }
            canvas.drawText(w.optString("t"), 0, -(paint.ascent() + paint.descent()) / 2f, paint);
            paint.clearShadowLayer();
            canvas.restore();
        }
        return true;
    }

    /** `surface` false when the widget's own layout already paints the rounded background. */
    static Bitmap render(Context context, JSONObject state, int width, int height, boolean surface) {
        JSONObject look = AxxLyricsStore.readLook(context), palette = look == null ? null : look.optJSONObject("palette");
        boolean dark = AxxWidgetTheme.dark(context);
        // the owner's palette wins over the phone's day/night look; without one the widget keeps its normal colours
        int background = colourOf(palette, "bg", dark ? 0xFF151922 : 0xFFFFFFFF), ink = colourOf(palette, "text", dark ? 0xFFEDF0F6 : 0xFF202127),
            muted = colourOf(palette, "dim", dark ? 0xFFA7B0BF : 0xFF666A75), accent = colourOf(palette, "active", ACCENT);
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        android.graphics.Path corners = new android.graphics.Path();
        corners.addRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, android.graphics.Path.Direction.CW);
        canvas.clipPath(corners);
        if (surface) {
            paint.setColor(background);
            canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        }
        int glow = colourOf(palette, "accent", accent), echo = colourOf(palette, "echo", accent);
        if (palette != null && state != null && message(context, state) == null) backdrop(canvas, width, height, background, glow, echo);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 14 * density, room = width - 2 * pad;
        String message = message(context, state);
        if (message != null) {
            words.setTypeface(face(look, false));
            words.setTextSize(14 * density * font);
            words.setColor(muted);
            StaticLayout layout = wrap(message, words, (int) room, 4);
            canvas.save(); canvas.translate(pad, (height - layout.getHeight()) / 2f); layout.draw(canvas); canvas.restore();
            return bitmap;
        }
        JSONArray lines = state.optJSONArray("lines");
        double positionNow = AxxLyricsStore.positionShown(state, System.currentTimeMillis());
        JSONObject chunk = look != null && !look.optBoolean("reduced", false) ? AxxLyricsStore.chunkAt(look, state.optString("track_key", ""), positionNow * 1000) : null;
        if (chunk != null && poster(canvas, look, chunk, width, height, density, ink, muted, accent, background, glow)) return bitmap;
        int index = AxxLyricsStore.indexAt(lines, positionNow);
        // header: the song, small
        words.setTypeface(face(look, false));
        words.setTextSize(11 * density * font);
        words.setColor(muted);
        String head = state.optString("title") + " · " + state.optString("artist");
        canvas.drawText(TextUtils.ellipsize(head, words, room, TextUtils.TruncateAt.END).toString(), pad, pad + 10 * density * font, words);
        float top = pad + 20 * density * font, bottom = height - pad, available = bottom - top;
        String previous = index >= 1 ? lines.optJSONArray(index - 1).optString(1) : "", current = index >= 0 ? lines.optJSONArray(index).optString(1) : "♪",
            next1 = index + 1 < lines.length() ? lines.optJSONArray(index + 1).optString(1) : "", next2 = index + 2 < lines.length() ? lines.optJSONArray(index + 2).optString(1) : "";
        if (current.isEmpty()) current = "♪";
        TextPaint big = new TextPaint(Paint.ANTI_ALIAS_FLAG), side = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        big.setTypeface(face(look, true));
        big.setColor(accent);
        if (palette != null && !lightSurface(background)) big.setShadowLayer(7 * density, 0, 0, glow);
        side.setTypeface(face(look, false));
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
        float width = Math.max(150, widthDp) * density, height = Math.max(100, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxLyricsStore.readForDisplay(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink), true));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, description(context, state));
        // In local mode a tap only repaints: lookup is explicit inside the app.
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, 72,
            new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "lyrics"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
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
