package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;
import android.widget.RemoteViews;

/**
 * Home-screen shortcut tiles. Android widgets only accept taps, never drags, so the Touchpad tile opens the
 * app's full-screen touchpad straight away; the PC still has to have approved remote input for this phone.
 * A tile carries no data, starts no service and never touches the network.
 */
public abstract class AxxShortcutWidget extends AppWidgetProvider {
    static final String EXTRA_TARGET = "axx_target";
    private static final int MAX_PIXELS = 600_000;

    /** What the app should open: "touchpad" or "chat" (the plugin allowlists these). */
    abstract String target();
    abstract String title();
    abstract String subtitle();
    abstract int accent();
    abstract int requestCode();
    abstract void icon(Canvas canvas, Paint paint, float cx, float cy, float size);

    static Bitmap render(Context context, AxxShortcutWidget spec, int width, int height) {
        boolean dark = (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int background = dark ? 0xFF151922 : 0xFFFFFFFF, ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(background);
        canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        float pad = 10 * density, badge = Math.min(height - 2 * pad, 44 * density);
        float cy = height / 2f;
        paint.setColor((spec.accent() & 0x00FFFFFF) | 0x33000000);
        canvas.drawRoundRect(new RectF(pad, cy - badge / 2, pad + badge, cy + badge / 2), badge * 0.32f, badge * 0.32f, paint);
        paint.setColor(spec.accent());
        spec.icon(canvas, paint, pad + badge / 2, cy, badge * 0.62f);
        float textX = pad + badge + 10 * density, room = Math.max(0, width - textX - pad);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(15 * density * font);
        words.setColor(ink);
        boolean twoLines = height >= (46 * density * font) + 2 * pad * 0.4f;
        float titleY = twoLines ? cy - 2 * density : cy + 5 * density * font;
        canvas.drawText(TextUtils.ellipsize(spec.title(), words, room, TextUtils.TruncateAt.END).toString(), textX, titleY, words);
        if (twoLines) {
            words.setTypeface(Typeface.DEFAULT);
            words.setTextSize(11 * density * font);
            words.setColor(muted);
            canvas.drawText(TextUtils.ellipsize(spec.subtitle(), words, room, TextUtils.TruncateAt.END).toString(), textX, cy + 14 * density * font, words);
        }
        return bitmap;
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id, AxxShortcutWidget spec) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 160 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 160);
        int heightDp = options == null ? 60 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 60);
        float width = Math.max(100, widthDp) * density, height = Math.max(40, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_shortcut_widget);
        views.setImageViewBitmap(R.id.axx_shortcut_image, render(context, spec, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_shortcut_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_shortcut_image, spec.title() + ". " + spec.subtitle() + ".");
        Intent open = new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN).putExtra(EXTRA_TARGET, spec.target())
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        // Each tile needs its own request code: PendingIntents ignore extras when deciding whether two are the same.
        views.setOnClickPendingIntent(R.id.axx_shortcut_root, PendingIntent.getActivity(context, spec.requestCode(), open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return views;
    }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id, this));
    }

    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        manager.updateAppWidget(id, views(context, manager, id, this));
    }
}
