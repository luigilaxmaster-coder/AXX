package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

/** Current transcript is held in process; the launcher may retain its last RemoteViews. */
public final class AxxAmbientWidget extends AppWidgetProvider {
    private static volatile String text = "";
    static void updateText(Context context, String value) {
        text = value == null ? "" : value.substring(0, Math.min(value.length(), 1000));
        refresh(context);
    }
    static void refresh(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, AxxAmbientWidget.class));
        for (int id : ids) manager.updateAppWidget(id, views(context));
    }
    private static RemoteViews views(Context context) {
        RemoteViews view = new RemoteViews(context.getPackageName(), R.layout.axx_ambient_widget);
        boolean active = AxxAmbientAudioService.isStreaming();
        view.setTextViewText(R.id.axx_ambient_text, active && !text.isEmpty() ? text : active ? "Esperando transcripción…" : "Inicia una sesión en AXX");
        view.setTextViewText(R.id.axx_ambient_status, active ? "Sesión activa · toca para abrir AXX" : "Sin sesión activa");
        Intent intent = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        view.setOnClickPendingIntent(R.id.axx_ambient_root, PendingIntent.getActivity(context, 3402, intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return view;
    }
    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context));
    }
}
