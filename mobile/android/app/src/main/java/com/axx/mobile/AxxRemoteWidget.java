package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

/**
 * Home-screen remote keys. Every button is its own tap target wired to one allowlisted operation in
 * {@link AxxRemoteReceiver}; the widget holds no data, no connection and no credentials.
 */
public abstract class AxxRemoteWidget extends AppWidgetProvider {
    abstract int layout();
    abstract int[] ids();
    abstract String[] ops();
    abstract int codeBase();
    int[] accents() { return new int[0]; }
    int[] plainExtras() { return new int[0]; }
    void extras(Context context, RemoteViews views) {}

    final RemoteViews views(Context context) {
        RemoteViews views = new RemoteViews(context.getPackageName(), layout());
        int[] ids = ids();
        String[] ops = ops();
        for (int i = 0; i < ids.length; i++) {
            Intent send = new Intent(context, AxxRemoteReceiver.class).setAction(AxxRemoteReceiver.ACTION).putExtra(AxxRemoteReceiver.EXTRA_OP, ops[i]);
            // Request codes are unique per key: PendingIntents ignore extras when deciding whether two are the same.
            views.setOnClickPendingIntent(ids[i], PendingIntent.getBroadcast(context, codeBase() + i, send, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        }
        extras(context, views);
        java.util.List<Integer> plain = new java.util.ArrayList<>();
        for (int id : ids) { boolean accent = false; for (int a : accents()) accent |= a == id; if (!accent) plain.add(id); }
        for (int id : plainExtras()) plain.add(id);
        int[] plainKeys = new int[plain.size()];
        for (int i = 0; i < plainKeys.length; i++) plainKeys[i] = plain.get(i);
        AxxWidgetTheme.style(context, views, plainKeys, accents());
        return views;
    }

    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] widgetIds) {
        for (int id : widgetIds) manager.updateAppWidget(id, views(context));
    }
}
