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
import android.text.TextUtils;
import android.view.View;
import android.widget.RemoteViews;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Home-screen AI spend widget (router estimated cost by provider over 30 days).
 * Reads only the allowlisted snapshot in widgets-state.json.
 */
public class AxxUsageWidget extends AppWidgetProvider {
    private static final int MAX_PIXELS = 800_000;

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxUsageWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxUsageWidget.class))) {
            manager.updateAppWidget(id, views(context, manager, id));
        }
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int bg = dark ? 0xFF151922 : 0xFFFFFFFF;
        int ink = dark ? 0xFFEDF0F6 : 0xFF202127;
        int muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        int accent = 0xFF22B8CF;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));

        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(bg);
        canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);

        float pad = 14 * density;
        android.text.TextPaint words = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(13.5f * density * font);
        words.setColor(ink);
        canvas.drawText("Consumo de IA · 30d", pad, pad + 13 * density * font, words);

        boolean hidden = state != null && state.optBoolean("hidden", false);
        JSONObject usage = state != null ? state.optJSONObject("provider_usage") : null;
        float y = pad + 32 * density * font;

        if (state == null || hidden) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(12 * density * font);
            words.setColor(muted);
            canvas.drawText(hidden ? "Oculto por privacidad" : "Abre Axx para cargar consumo", pad, y + 8 * density, words);
            return bitmap;
        }
        if (usage == null || !"available".equals(usage.optString("state"))) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(12 * density * font);
            words.setColor(muted);
            canvas.drawText("Sin presupuestos o sin registros", pad, y + 8 * density, words);
            return bitmap;
        }
        JSONObject month = usage.optJSONObject("windows") != null ? usage.optJSONObject("windows").optJSONObject("month") : null;
        JSONArray rows = month != null ? month.optJSONArray("providers") : null;
        if (rows == null || rows.length() == 0) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(12 * density * font);
            words.setColor(muted);
            canvas.drawText("Sin solicitudes en los últimos 30 días", pad, y + 8 * density, words);
        } else {
            int maxRows = Math.min(rows.length(), Math.max(1, (int) ((height - y - 20 * density) / (20 * density * font))));
            for (int i = 0; i < maxRows; i++) {
                JSONObject item = rows.optJSONObject(i);
                if (item == null) continue;
                String name = item.optString("provider", "Proveedor");
                String cost = String.format(Locale.US, "$%.4f", item.optDouble("estimated_cost_usd", 0.0));
                words.setTypeface(Typeface.DEFAULT_BOLD);
                words.setTextSize(11.5f * density * font);
                words.setColor(accent);
                float costW = words.measureText(cost);
                canvas.drawText(cost, width - pad - costW, y, words);
                words.setTypeface(Typeface.DEFAULT);
                words.setColor(ink);
                canvas.drawText(TextUtils.ellipsize(name, words, width - 2 * pad - costW - 8 * density, TextUtils.TruncateAt.END).toString(), pad, y, words);
                y += 19 * density * font;
            }
        }
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(9.5f * density * font);
        words.setColor(muted);
        canvas.drawText("Estimación del router · " + AxxAgentsWidget.age(state.optLong("saved_at", 0)), pad, height - pad * 0.65f, words);
        return bitmap;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 220 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 220);
        int heightDp = options == null ? 140 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 140);
        float width = Math.max(120, widthDp) * density, height = Math.max(100, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = AxxAgentsWidget.readState(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget);
        views.setImageViewBitmap(R.id.axx_agents_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_agents_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_agents_image, "Axx · Consumo de IA");
        Intent refresh = new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "agents");
        views.setOnClickPendingIntent(R.id.axx_agents_root, PendingIntent.getBroadcast(context, 160, refresh, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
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
