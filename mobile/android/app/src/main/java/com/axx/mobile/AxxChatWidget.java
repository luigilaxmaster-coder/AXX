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
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;
import android.widget.RemoteViews;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Chat with Axx on the home screen: the latest messages, a window to type or dictate (it sends to the PC and shows the
 * answer without opening the app), a refresh key and a shortcut to the full chat. It paints the last summary stored by
 * {@link AxxChatStore}; the keys fetch fresh data themselves. Colour mirrors the board's chat widget (test_widgets.py).
 */
public class AxxChatWidget extends AppWidgetProvider {
    static final int ACCENT = 0xFFE0A83A;
    private static final int MAX_PIXELS = 700_000;

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxChatWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxChatWidget.class)).length;
    }

    private static String age(long savedAt) {
        long minutes = Math.max(0, (System.currentTimeMillis() - savedAt) / 60_000L);
        return minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : minutes < 1440 ? "hace " + Math.round(minutes / 60.0) + " h" : "hace " + Math.round(minutes / 1440.0) + " d";
    }

    private static String reasonText(String reason) {
        return "history_disabled".equals(reason) ? "Activa «Guardar historial» en el chat del PC." : "no_conversation".equals(reason) ? "Elige una conversación guardada en Axx del PC." : "El chat no está disponible.";
    }

    static String description(JSONObject state) {
        if (state == null) return "Axx · Chat. Abre Axx para cargar el chat.";
        if (state.optBoolean("hidden", false)) return "Axx · Chat. Mensajes ocultos por tu ajuste de privacidad.";
        JSONArray messages = state.optJSONArray("messages");
        StringBuilder out = new StringBuilder("Axx · Chat. ");
        for (int i = Math.max(0, messages.length() - 2); i < messages.length(); i++) {
            JSONObject message = messages.optJSONObject(i);
            out.append("user".equals(message.optString("role")) ? "Tú: " : "Axx: ").append(message.optString("text")).append(". ");
        }
        return out.append("Actualizado ").append(age(state.optLong("saved_at", 0))).append(".").toString();
    }

    private static StaticLayout wrap(String text, TextPaint paint, int width, int maxLines) {
        return StaticLayout.Builder.obtain(text, 0, text.length(), paint, Math.max(10, width)).setMaxLines(maxLines).setEllipsize(TextUtils.TruncateAt.END)
            .setAlignment(Layout.Alignment.ALIGN_NORMAL).build();
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75, bubble = dark ? 0xFF222A38 : 0xFFEEF1F6, accentInk = 0xFF2A1F05;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 12 * density, top = pad;
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(14 * density * font);
        words.setColor(ink);
        canvas.drawText("Chat con Axx", pad, top + 12 * density * font, words);
        boolean pending = state != null && state.optBoolean("pending", false);
        boolean blocked = state != null && !state.optBoolean("available", true);
        String badge = state == null ? "" : pending ? "Axx responde…" : blocked ? "Bloqueado" : "Listo";
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(11 * density * font);
        words.setColor(pending ? ACCENT : muted);
        canvas.drawText(badge, width - pad - words.measureText(badge), top + 12 * density * font, words);
        top += 24 * density * font;
        float bottom = height - pad;
        String note = null;
        List<JSONObject> shown = new ArrayList<>();
        if (state == null) note = "Abre Axx una vez para cargar tu chat.";
        else if (state.optBoolean("hidden", false)) note = "Mensajes ocultos por tu ajuste de privacidad.";
        else if (blocked) note = reasonText(state.optString("reason", ""));
        else if (state.optJSONArray("messages").length() == 0) note = "Todavía no hay mensajes. Pulsa Escribir.";
        if (note != null) {
            words.setColor(muted);
            words.setTextSize(13 * density * font);
            StaticLayout layout = wrap(note, words, (int) (width - 2 * pad), 4);
            canvas.save(); canvas.translate(pad, top + 4 * density); layout.draw(canvas); canvas.restore();
            return bitmap;
        }
        JSONArray messages = state.optJSONArray("messages");
        TextPaint body = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        body.setTextSize(13 * density * font);
        float maxWidth = width * 0.8f, padH = 10 * density, padV = 7 * density, gap = 6 * density, room = bottom - top - 16 * density;
        List<StaticLayout> layouts = new ArrayList<>();
        float used = 0;
        for (int i = messages.length() - 1; i >= 0; i--) {   // newest first, as many as fit
            JSONObject message = messages.optJSONObject(i);
            StaticLayout layout = wrap(message.optString("text"), body, (int) (maxWidth - 2 * padH), 3);
            float h = layout.getHeight() + 2 * padV;
            if (!shown.isEmpty() && used + h + gap > room) break;
            shown.add(0, message); layouts.add(0, layout); used += h + gap;
        }
        float y = top;
        for (int i = 0; i < shown.size(); i++) {
            boolean mine = "user".equals(shown.get(i).optString("role"));
            StaticLayout layout = layouts.get(i);
            float w = 0;
            for (int line = 0; line < layout.getLineCount(); line++) w = Math.max(w, layout.getLineWidth(line));
            float boxW = w + 2 * padH, boxH = layout.getHeight() + 2 * padV, left = mine ? width - pad - boxW : pad;
            paint.setColor(mine ? ACCENT : bubble);
            canvas.drawRoundRect(new RectF(left, y, left + boxW, y + boxH), 14 * density, 14 * density, paint);
            body.setColor(mine ? accentInk : ink);
            canvas.save(); canvas.translate(left + padH, y + padV); layout.draw(canvas); canvas.restore();
            y += boxH + gap;
        }
        words.setTextSize(10 * density * font);
        words.setColor(muted);
        canvas.drawText("Actualizado " + age(state.optLong("saved_at", 0)), pad, height - 4 * density, words);
        return bitmap;
    }

    private static PendingIntent activity(Context context, int code, Intent intent) {
        return PendingIntent.getActivity(context, code, intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 160 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 160);
        float width = Math.max(150, widthDp) * density, height = Math.max(60, heightDp - 64) * density;   // the key row takes the rest
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxChatStore.read(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_chat_panel_widget);
        views.setImageViewBitmap(R.id.chat_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setContentDescription(R.id.chat_image, description(state));
        views.setViewVisibility(R.id.chat_placeholder, View.GONE);
        views.setOnClickPendingIntent(R.id.chat_image, activity(context, 14, new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN).putExtra(AxxShortcutWidget.EXTRA_TARGET, "chat")));
        views.setOnClickPendingIntent(R.id.chat_write, activity(context, 11, new Intent(context, AxxQuickInputActivity.class).putExtra(AxxQuickInputActivity.EXTRA_MODE, "chat")));
        views.setOnClickPendingIntent(R.id.chat_voice, activity(context, 12, new Intent(context, AxxQuickInputActivity.class).putExtra(AxxQuickInputActivity.EXTRA_MODE, "chat").putExtra(AxxQuickInputActivity.EXTRA_VOICE, true)));
        views.setOnClickPendingIntent(R.id.chat_refresh, PendingIntent.getBroadcast(context, 13,
            new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "chat"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        AxxWidgetTheme.style(context, views, new int[]{R.id.chat_voice, R.id.chat_refresh}, new int[]{R.id.chat_write});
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
