package com.axx.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.media.AudioManager;
import android.widget.Toast;

/** Explicit, non-exported widget actions; never falls back to PC on failure. */
public class AxxLocalMediaReceiver extends BroadcastReceiver {
    static final String ACTION = "com.axx.mobile.LOCAL_MEDIA";
    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION.equals(intent.getAction()) || !AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))) return;
        String op = intent.getStringExtra("op");
        try {
            if ("volume_down".equals(op) || "volume_up".equals(op) || "volume_mute".equals(op)) {
                AudioManager audio = context.getSystemService(AudioManager.class);
                if (audio == null) throw new IllegalStateException("Volumen no disponible");
                int direction = "volume_down".equals(op) ? AudioManager.ADJUST_LOWER
                    : "volume_up".equals(op) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_TOGGLE_MUTE;
                audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, direction, AudioManager.FLAG_SHOW_UI);
            } else AxxLocalMedia.control(context, op == null ? "" : op, null);
        }
        catch (IllegalArgumentException | IllegalStateException error) { Toast.makeText(context, error.getMessage(), Toast.LENGTH_SHORT).show(); }
    }
}
