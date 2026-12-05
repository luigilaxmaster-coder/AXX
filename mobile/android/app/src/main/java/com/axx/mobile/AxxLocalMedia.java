package com.axx.mobile;

import android.content.ComponentName;
import android.content.Context;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.SystemClock;
import android.provider.Settings;
import org.json.JSONArray;
import org.json.JSONObject;

/** Opt-in access to Spotify's Android media session. Never reads notification contents. */
final class AxxLocalMedia {
    static final String PHONE = "PHONE_LOCAL", PC = "PC_REMOTE";
    private static final String SPOTIFY = "com.spotify.music";
    private static final String PREFS = "axx_media_source";

    private AxxLocalMedia() {}

    static String source(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("source", PC);
    }
    static void setSource(Context context, String source) {
        if (!AxxMediaPolicy.validSource(source)) throw new IllegalArgumentException("Fuente no válida");
        if (!context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("source", source).commit())
            throw new IllegalStateException("No se pudo guardar la fuente");
        AxxMediaWidget.refreshAll(context);
        AxxLyricsWidget.refreshAll(context);
        AxxRefreshReceiver.scheduleLyrics(context, 500L);
    }
    static boolean permitted(Context context) {
        String flat = Settings.Secure.getString(context.getContentResolver(), "enabled_notification_listeners");
        ComponentName component = new ComponentName(context, AxxMediaListenerService.class);
        return AxxMediaPolicy.listenerEnabled(flat, component.flattenToString(), component.flattenToShortString());
    }
    static MediaController controller(Context context) {
        if (!permitted(context)) return null;
        MediaSessionManager manager = context.getSystemService(MediaSessionManager.class);
        if (manager == null) return null;
        try {
            MediaController fallback = null;
            for (MediaController c : manager.getActiveSessions(new ComponentName(context, AxxMediaListenerService.class))) {
                if (!SPOTIFY.equals(c.getPackageName())) continue;
                PlaybackState state = c.getPlaybackState();
                if (state != null && state.getState() == PlaybackState.STATE_PLAYING) return c;
                if (fallback == null) fallback = c;
            }
            return fallback;
        } catch (SecurityException denied) { return null; }
    }
    private static String clean(CharSequence input) {
        if (input == null) return "";
        String value = input.toString().replaceAll("[\\p{Cntrl}]", "").trim();
        return value.length() <= 200 ? value : value.substring(0, 200);
    }
    private static void addAction(JSONArray actions, long available, long bit, String name) {
        if ((available & bit) != 0) actions.put(name);
    }
    static JSONObject snapshot(Context context) throws Exception {
        JSONObject out = new JSONObject().put("version", 1).put("source_id", PHONE)
            .put("observed_at", System.currentTimeMillis()).put("observed_elapsed_ms", SystemClock.elapsedRealtime());
        if (!permitted(context)) return out.put("status", "permission_required");
        MediaController c = controller(context);
        if (c == null) return out.put("status", "no_session");
        MediaMetadata meta = c.getMetadata();
        PlaybackState state = c.getPlaybackState();
        long actions = state == null ? 0 : state.getActions();
        JSONArray supported = new JSONArray();
        addAction(supported, actions, PlaybackState.ACTION_PLAY, "play");
        addAction(supported, actions, PlaybackState.ACTION_PAUSE, "pause");
        addAction(supported, actions, PlaybackState.ACTION_SKIP_TO_NEXT, "next");
        addAction(supported, actions, PlaybackState.ACTION_SKIP_TO_PREVIOUS, "previous");
        addAction(supported, actions, PlaybackState.ACTION_SEEK_TO, "seek");
        String playback = state == null ? "unknown" : state.getState() == PlaybackState.STATE_PLAYING ? "playing"
            : state.getState() == PlaybackState.STATE_PAUSED ? "paused" : "stopped";
        out.put("status", "available").put("package", SPOTIFY)
            .put("session_id", Integer.toHexString(c.getSessionToken().hashCode()))
            .put("title", meta == null ? "" : clean(meta.getText(MediaMetadata.METADATA_KEY_TITLE)))
            .put("artist", meta == null ? "" : clean(meta.getText(MediaMetadata.METADATA_KEY_ARTIST)))
            .put("album", meta == null ? "" : clean(meta.getText(MediaMetadata.METADATA_KEY_ALBUM)))
            .put("track_id", meta == null ? "" : clean(meta.getText(MediaMetadata.METADATA_KEY_MEDIA_ID)))
            .put("duration_ms", meta == null ? 0 : Math.max(0, meta.getLong(MediaMetadata.METADATA_KEY_DURATION)))
            .put("playback_state", playback).put("supported_actions", supported);
        if (state != null) {
            long projected = AxxMediaPolicy.projectedPosition(state.getPosition(), state.getLastPositionUpdateTime(),
                SystemClock.elapsedRealtime(), meta == null ? 0 : meta.getLong(MediaMetadata.METADATA_KEY_DURATION),
                state.getPlaybackSpeed(), state.getState() == PlaybackState.STATE_PLAYING);
            out.put("position_ms", state.getPosition() < 0 ? JSONObject.NULL : state.getPosition())
                .put("position_observed_elapsed_ms", state.getLastPositionUpdateTime())
                .put("position_projected_ms", projected < 0 ? JSONObject.NULL : projected)
                .put("playback_rate", Float.isFinite(state.getPlaybackSpeed()) ? state.getPlaybackSpeed() : JSONObject.NULL);
        }
        return out;
    }
    static void control(Context context, String action, Long position) {
        MediaController c = controller(context);
        if (c == null) throw new IllegalStateException(permitted(context) ? "Spotify no tiene una sesión activa" : "Falta acceso multimedia");
        PlaybackState s = c.getPlaybackState();
        long available = s == null ? 0 : s.getActions();
        MediaController.TransportControls controls = c.getTransportControls();
        switch (action) {
            case "play": require(available, PlaybackState.ACTION_PLAY); controls.play(); break;
            case "pause": require(available, PlaybackState.ACTION_PAUSE); controls.pause(); break;
            case "next": require(available, PlaybackState.ACTION_SKIP_TO_NEXT); controls.skipToNext(); break;
            case "previous": require(available, PlaybackState.ACTION_SKIP_TO_PREVIOUS); controls.skipToPrevious(); break;
            case "seek":
                require(available, PlaybackState.ACTION_SEEK_TO);
                long duration = c.getMetadata() == null ? 0 : c.getMetadata().getLong(MediaMetadata.METADATA_KEY_DURATION);
                if (!AxxMediaPolicy.validSeek(position, duration)) throw new IllegalArgumentException("Posición no válida");
                controls.seekTo(position); break;
            case "toggle":
                if (s != null && s.getState() == PlaybackState.STATE_PLAYING) { require(available, PlaybackState.ACTION_PAUSE); controls.pause(); }
                else { require(available, PlaybackState.ACTION_PLAY); controls.play(); }
                break;
            default: throw new IllegalArgumentException("Acción no válida");
        }
    }
    private static void require(long available, long action) {
        if (!AxxMediaPolicy.supports(available, action)) throw new IllegalStateException("Spotify no admite esta acción ahora");
    }
}
