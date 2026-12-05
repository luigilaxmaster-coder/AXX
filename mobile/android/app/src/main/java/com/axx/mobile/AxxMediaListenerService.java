package com.axx.mobile;

import android.content.ComponentName;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.Handler;
import android.os.Looper;
import android.service.notification.NotificationListenerService;

/** Receives session changes only. Notification payloads are neither inspected nor stored. */
public class AxxMediaListenerService extends NotificationListenerService {
    private final Handler main = new Handler(Looper.getMainLooper());
    private MediaSessionManager manager;
    private MediaController observed;
    private final MediaController.Callback callback = new MediaController.Callback() {
        @Override public void onMetadataChanged(MediaMetadata metadata) { changed(); }
        @Override public void onPlaybackStateChanged(PlaybackState state) { changed(); }
        @Override public void onSessionDestroyed() { attach(); }
    };
    private final MediaSessionManager.OnActiveSessionsChangedListener sessions = controllers -> attach();

    @Override public void onListenerConnected() {
        super.onListenerConnected();
        manager = getSystemService(MediaSessionManager.class);
        if (manager != null) {
            try { manager.addOnActiveSessionsChangedListener(sessions, new ComponentName(this, AxxMediaListenerService.class), main); }
            catch (SecurityException ignored) { manager = null; }
        }
        attach();
    }
    private void attach() {
        MediaController next = AxxLocalMedia.controller(this);
        if (observed != null) observed.unregisterCallback(callback);
        observed = next;
        if (observed != null) observed.registerCallback(callback, main);
        changed();
    }
    private void changed() {
        if (AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(this))) AxxMediaWidget.refreshAll(this);
        AxxLyricsWidget.onLocalSessionChanged(this);
        AxxLocalMediaPlugin.sessionChanged(getApplicationContext());
    }
    @Override public void onListenerDisconnected() {
        cleanup();
        super.onListenerDisconnected();
        changed();
    }
    @Override public void onDestroy() { cleanup(); super.onDestroy(); }
    private void cleanup() {
        if (observed != null) { observed.unregisterCallback(callback); observed = null; }
        if (manager != null) { manager.removeOnActiveSessionsChangedListener(sessions); manager = null; }
    }
}
