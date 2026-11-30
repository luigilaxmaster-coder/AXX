package com.axx.mobile;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

/** Mouse keys for the home screen: cursor pad, clicks and scroll, plus a button that opens the full-screen touchpad. */
public class AxxTouchpadWidget extends AxxRemoteWidget {
    @Override int layout() { return R.layout.axx_remote_pad_widget; }
    @Override int codeBase() { return 100; }
    @Override int[] accents() { return new int[]{R.id.pad_click}; }
    @Override int[] plainExtras() { return new int[]{R.id.pad_full}; }
    @Override int[] ids() {
        return new int[]{R.id.pad_up, R.id.pad_down, R.id.pad_left, R.id.pad_right, R.id.pad_click, R.id.pad_double, R.id.pad_right_click, R.id.pad_scroll_up, R.id.pad_scroll_down};
    }
    @Override String[] ops() {
        return new String[]{"mv:U", "mv:D", "mv:L", "mv:R", "click:left", "dbl:left", "click:right", "scroll:up", "scroll:down"};
    }
    @Override void extras(Context context, RemoteViews views) {
        Intent open = new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN).putExtra(AxxShortcutWidget.EXTRA_TARGET, "touchpad")
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        views.setOnClickPendingIntent(R.id.pad_full, PendingIntent.getActivity(context, 2, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
    }
}
