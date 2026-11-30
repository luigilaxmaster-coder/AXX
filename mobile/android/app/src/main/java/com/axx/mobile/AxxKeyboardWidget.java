package com.axx.mobile;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

/** Keyboard keys for the home screen: editing keys, arrows, copy/paste/undo, Alt+Tab, Windows keys and a button to type text on the PC. */
public class AxxKeyboardWidget extends AxxRemoteWidget {
    @Override int layout() { return R.layout.axx_remote_keys_widget; }
    @Override int codeBase() { return 200; }
    @Override int[] accents() { return new int[]{R.id.key_enter, R.id.key_type}; }
    @Override int[] ids() {
        return new int[]{R.id.key_esc, R.id.key_tab, R.id.key_backspace, R.id.key_enter, R.id.key_left, R.id.key_up, R.id.key_down, R.id.key_right,
            R.id.key_copy, R.id.key_paste, R.id.key_undo, R.id.key_selectall, R.id.key_alttab, R.id.key_desktop, R.id.key_win, R.id.key_delete, R.id.key_space};
    }
    @Override String[] ops() {
        return new String[]{"key:Escape", "key:Tab", "key:Backspace", "key:Enter", "key:ArrowLeft", "key:ArrowUp", "key:ArrowDown", "key:ArrowRight",
            "combo:ctrl+c", "combo:ctrl+v", "combo:ctrl+z", "combo:ctrl+a", "combo:alt+tab", "combo:win+d", "key:Meta", "key:Delete", "key:Space"};
    }
    @Override void extras(Context context, RemoteViews views) {
        Intent type = new Intent(context, AxxQuickInputActivity.class).putExtra(AxxQuickInputActivity.EXTRA_MODE, "type").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        views.setOnClickPendingIntent(R.id.key_type, PendingIntent.getActivity(context, 210, type, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
    }
}
