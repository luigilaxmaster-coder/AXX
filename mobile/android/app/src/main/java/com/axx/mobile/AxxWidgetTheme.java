package com.axx.mobile;

import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.widget.RemoteViews;

/**
 * Light or dark look of the home-screen widgets: follow the phone (default), or force one. Widgets are drawn by the launcher
 * process, so a forced look is applied explicitly: the bitmap widgets read {@link #dark}, and the key widgets get their
 * backgrounds and text colours through RemoteViews methods. The choice is only a presentation preference; it holds no data
 * and grants nothing.
 */
final class AxxWidgetTheme {
    private AxxWidgetTheme() {}

    static final String AUTO = "auto", LIGHT = "light", DARK = "dark";
    private static final String PREFS = "axx_widget_theme", KEY = "mode";
    static final int INK_LIGHT = 0xFF202127, INK_DARK = 0xFFEDF0F6;

    static String mode(Context context) {
        String value = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, AUTO);
        return LIGHT.equals(value) || DARK.equals(value) ? value : AUTO;
    }

    /** Stores the mode (only the three known values) and repaints every widget at once. */
    static void setMode(Context context, String mode) {
        if (!AUTO.equals(mode) && !LIGHT.equals(mode) && !DARK.equals(mode)) throw new IllegalArgumentException("Unknown widget look");
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, mode).apply();
        refreshAll(context);
    }

    static boolean dark(Context context) {
        String mode = mode(context);
        if (DARK.equals(mode)) return true;
        if (LIGHT.equals(mode)) return false;
        return (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** Surface, plain keys (face and ink) and accent keys (ink only; the accent face is the same in both looks). */
    static void style(Context context, RemoteViews views, int[] plainKeys, int[] accentKeys) {
        boolean dark = dark(context);
        views.setInt(R.id.axx_root, "setBackgroundResource", dark ? R.drawable.axx_widget_bg_dark : R.drawable.axx_widget_bg_light);
        for (int id : plainKeys) {
            views.setInt(id, "setBackgroundResource", dark ? R.drawable.axx_key_bg_dark : R.drawable.axx_key_bg_light);
            views.setTextColor(id, dark ? INK_DARK : INK_LIGHT);
        }
        for (int id : accentKeys) views.setTextColor(id, 0xFFFFFFFF);
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        AxxAgentsWidget.refreshAll(context);
        AxxSingleAgentWidget.refreshAll(context);
        AxxUsageWidget.refreshAll(context);
        AxxStatusWidget.refreshAll(context);
        AxxTelegramWidget.refreshAll(context);
        AxxLyricsWidget.refreshAll(context);
        AxxChatWidget.refreshAll(context);
        AxxAvatarWidget.refreshAll(context);
        for (AxxRemoteWidget remote : new AxxRemoteWidget[]{new AxxTouchpadWidget(), new AxxKeyboardWidget(), new AxxMediaWidget()}) {
            int[] ids = manager.getAppWidgetIds(new ComponentName(context, remote.getClass()));
            if (ids.length > 0) manager.updateAppWidget(ids, remote.views(context));
        }
    }
}
