package com.axx.mobile;

import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.text.TextPaint;
import android.text.TextUtils;
import android.widget.RemoteViews;
import org.json.JSONObject;

/**
 * "Axx · Música": what plays on the PC and its transport. Previous, play/pause, next, volume down, mute and volume up are the
 * PC's own media keys, sent through the same approved remote-control lease as the keyboard widget (the PC must have approved
 * control for this phone, and it still drops control whenever its own mouse or keyboard is used). The title is whatever the
 * Notch last reported, with its age; it is never invented.
 */
public class AxxMediaWidget extends AxxRemoteWidget {
    @Override int layout() { return R.layout.axx_remote_media_widget; }
    @Override int codeBase() { return 300; }
    @Override int[] accents() { return new int[]{R.id.media_play}; }
    @Override int[] ids() {
        return new int[]{R.id.media_prev, R.id.media_play, R.id.media_next, R.id.media_vol_down, R.id.media_mute, R.id.media_vol_up};
    }
    @Override String[] ops() {
        return new String[]{"key:MediaPrevious", "key:MediaPlayPause", "key:MediaNext", "key:VolumeDown", "key:VolumeMute", "key:VolumeUp"};
    }

    static String headline(JSONObject state) {
        if (state == null) return "Abre Axx para cargar la música";
        if (state.optBoolean("hidden", false)) return "Música oculta";
        String title = state.optString("title", "");
        switch (state.optString("media_state")) {
            case "playing": case "paused": return title.isEmpty() ? "Sin título" : title;
            case "idle": return "Nada sonando";
            default: return "Música no disponible";
        }
    }

    static String detail(JSONObject state) {
        if (state == null || state.optBoolean("hidden", false)) return "";
        long minutes = Math.max(0, (System.currentTimeMillis() - state.optLong("saved_at", 0)) / 60_000L);
        String app = state.optString("app", "").replace(".exe", ""), age = minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : "hace " + Math.round(minutes / 60.0) + " h";
        String status = "playing".equals(state.optString("media_state")) ? "Suena" : "paused".equals(state.optString("media_state")) ? "En pausa" : "";
        return (status.isEmpty() ? "" : status + " · ") + (app.isEmpty() ? "" : app + " · ") + age;
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int ink = dark ? AxxWidgetTheme.INK_DARK : AxxWidgetTheme.INK_LIGHT, muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 10 * density, room = width - 2 * pad - 14 * density;
        boolean playing = state != null && !state.optBoolean("hidden", false) && "playing".equals(state.optString("media_state"));
        paint.setColor(playing ? 0xFF1DB954 : muted);
        canvas.drawCircle(pad + 4 * density, height / 2f - 8 * density * font, 4 * density, paint);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(15 * density * font);
        words.setColor(ink);
        canvas.drawText(TextUtils.ellipsize(headline(state), words, room, TextUtils.TruncateAt.END).toString(), pad + 14 * density, height / 2f - 4 * density * font, words);
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(11 * density * font);
        words.setColor(muted);
        canvas.drawText(TextUtils.ellipsize(detail(state), words, room, TextUtils.TruncateAt.END).toString(), pad + 14 * density, height / 2f + 12 * density * font, words);
        return bitmap;
    }

    @Override void extras(Context context, RemoteViews views) {
        float density = context.getResources().getDisplayMetrics().density;
        views.setImageViewBitmap(R.id.media_image, render(context, AxxStatusWidget.read(context), Math.round(330 * density), Math.round(56 * density)));
        views.setContentDescription(R.id.media_image, headline(AxxStatusWidget.read(context)) + ". " + detail(AxxStatusWidget.read(context)));
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, AxxMediaWidget.class));
        if (ids.length > 0) manager.updateAppWidget(ids, new AxxMediaWidget().views(context));
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxMediaWidget.class)).length;
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.schedule(context, 5_000L); }

    @Override public void onDisabled(Context context) { AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS); }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] widgetIds) {
        super.onUpdate(context, manager, widgetIds);
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);
    }
}
