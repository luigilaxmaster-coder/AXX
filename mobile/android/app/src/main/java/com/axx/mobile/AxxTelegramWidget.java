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
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;
import android.widget.RemoteViews;
import org.json.JSONObject;

/**
 * "Axx · Telegram": whether Axx's Telegram channel is working. Account and bot (configured, on or off), whether the channel's
 * worker is running and whether messages have actually been admitted. It is filled from the PC's own Telegram status through
 * the same /v1/widgets answer as the other widgets; nothing about chats, contacts or message text is read or shown.
 */
public class AxxTelegramWidget extends AppWidgetProvider {
    static final int BLUE = 0xFF29A8E0, GREEN = 0xFF1DB954, MAX_PIXELS = 600_000;

    static String chip(JSONObject state) {
        switch (state.optString("telegram")) {
            case "on": return state.optBoolean("tg_worker") ? "Funcionando" : "Activo, sin proceso";
            case "off": return "Apagado";
            case "not_configured": return "Sin configurar";
            default: return "No disponible";
        }
    }

    static String account(JSONObject state) {
        return state.optBoolean("tg_account") ? "Cuenta: activa" : "off".equals(state.optString("telegram")) || "on".equals(state.optString("telegram")) ? "Cuenta: apagada o sin vincular" : "Cuenta: sin vincular";
    }

    static String bot(JSONObject state) {
        return state.optBoolean("tg_bot") ? "Bot: activo" : "Bot: apagado o sin crear";
    }

    static String messages(JSONObject state) {
        if (!"on".equals(state.optString("telegram"))) return "Mensajes: sin actividad";
        return state.optBoolean("tg_messages") ? "Mensajes: se están recibiendo" : "Mensajes: aún sin verificar";
    }

    static String description(JSONObject state) {
        if (state == null) return "Axx · Telegram. Abre Axx para cargar su estado.";
        return "Axx · Telegram. " + chip(state) + ". " + account(state) + ". " + bot(state) + ". " + messages(state) + ".";
    }

    private static String age(long savedAt) {
        long minutes = Math.max(0, (System.currentTimeMillis() - savedAt) / 60_000L);
        return minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : minutes < 1440 ? "hace " + Math.round(minutes / 60.0) + " h" : "hace " + Math.round(minutes / 1440.0) + " d";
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
        canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 12 * density, room = width - 2 * pad;
        if (state == null) {
            words.setTextSize(13 * density * font);
            words.setColor(muted);
            canvas.drawText(TextUtils.ellipsize("Abre Axx para cargar el estado de Telegram", words, room, TextUtils.TruncateAt.END).toString(), pad, height / 2f, words);
            return bitmap;
        }
        boolean old = System.currentTimeMillis() - state.optLong("saved_at", 0) > 20L * 60_000L;
        boolean working = "on".equals(state.optString("telegram")) && state.optBoolean("tg_worker");
        float y = pad + 14 * density * font;
        paint.setColor(BLUE);
        paint.setAlpha(old ? 130 : 255);
        canvas.drawCircle(pad + 5 * density, y - 5 * density * font, 5 * density, paint);
        paint.setAlpha(255);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(15 * density * font);
        words.setColor(ink);
        canvas.drawText("Telegram", pad + 18 * density, y, words);
        String chip = chip(state);
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(12 * density * font);
        words.setColor(working && !old ? GREEN : muted);
        canvas.drawText(chip, width - pad - words.measureText(chip), y, words);
        String[] lines = {account(state), bot(state), messages(state)};
        float rowH = Math.max(16 * density * font, (height - y - pad - 18 * density * font) / 4f);
        words.setTextSize(13 * density * font);
        for (int i = 0; i < lines.length; i++) {
            words.setColor(old ? muted : ink);
            canvas.drawText(TextUtils.ellipsize(lines[i], words, room, TextUtils.TruncateAt.END).toString(), pad, y + rowH * (i + 1), words);
        }
        if ("not_configured".equals(state.optString("telegram"))) {
            words.setTextSize(12 * density * font);
            words.setColor(BLUE);
            canvas.drawText(TextUtils.ellipsize("Configúralo en Axx del PC · Telegram", words, room, TextUtils.TruncateAt.END).toString(), pad, y + rowH * 4, words);
        }
        words.setTextSize(10 * density * font);
        words.setColor(muted);
        canvas.drawText("Consultado " + age(state.optLong("saved_at", 0)) + (old ? " · dato anterior" : ""), pad, height - pad * 0.7f, words);
        return bitmap;
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxTelegramWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxTelegramWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 130 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 130);
        float width = Math.max(150, widthDp) * density, height = Math.max(100, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxStatusWidget.read(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, description(state));
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, 18,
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
