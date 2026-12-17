package com.axx.mobile;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.widget.Toast;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/**
 * Keeps the home-screen widgets that mirror the PC fresh, without the app. It handles the refresh keys and taps (chat, agents and
 * Now, and the shape keys of the avatar widget) and a quiet 10-minute tick that fetches the PC again and repaints every
 * dynamic widget, so ages and stale marks stay honest even when the PC is unreachable. The tick is an inexact alarm that
 * re-arms itself; it is armed again after a reboot or an app update. Not exported: no other app can trigger it.
 */
public class AxxRefreshReceiver extends BroadcastReceiver {
    static final String ACTION = "com.axx.mobile.REFRESH_WIDGET", EXTRA_WHAT = "what", EXTRA_STEP = "step";
    static final long TICK_MS = 10L * 60_000L;
    private static final int TICK_CODE = 17;
    private static final ThreadPoolExecutor WORK = new ThreadPoolExecutor(1, 1, 0L, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(1));

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null) return;
        Context app = context.getApplicationContext();
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            schedule(app, 60_000L);   // alarms do not survive a reboot or an update; the network needs a moment after boot
            return;
        }
        if (!ACTION.equals(action)) return;
        String what = intent.getStringExtra(EXTRA_WHAT), step = intent.getStringExtra(EXTRA_STEP);
        boolean tick = "tick".equals(what), avatar = "avatar".equals(what) && AxxAvatarClient.validStep(step);
        boolean lyricsTap = "lyrics".equals(what), lyricsTick = "lyrics_tick".equals(what);
        boolean centerAction = "center_refresh".equals(what) || "assistance_pause".equals(what)
            || "assistance_resume".equals(what) || "assistance_stop".equals(what);
        if (!tick && !avatar && !lyricsTap && !lyricsTick && !centerAction && !"chat".equals(what) && !"agents".equals(what)) return;
        PendingResult pending = goAsync();
        if (lyricsTap || lyricsTick) {
            try {
                WORK.execute(() -> {
                    try { lyricsTick(app, lyricsTap); } catch (Exception ignored) { /* offline: the held lyric stays and is repainted */ }
                    finally { pending.finish(); }
                });
            } catch (RejectedExecutionException busy) { pending.finish(); }
            return;
        }
        if (!tick) {
            String notice = avatar ? ("sync".equals(step) ? "Actualizando la forma…" : "Cambiando la forma de Axx…")
                : "chat".equals(what) ? "Actualizando el chat…"
                : centerAction ? (what.startsWith("assistance_") ? "Aplicando acción de asistencia…" : "Actualizando widgets…")
                : "Actualizando agentes…";
            toast(app, notice);
        }
        try {
            WORK.execute(() -> {
                try {
                    if (tick) tick(app);
                    else if (avatar) AxxAvatarWidget.write(app, AxxAvatarClient.step(app, step));
                    else if (what != null && (what.equals("center_refresh") || what.startsWith("assistance_"))) refreshCenter(app, what);
                    else refresh(app, what);
                } catch (Exception failure) { if (!tick) toast(app, AxxRemoteReceiver.describe(failure)); }
                finally {
                    if (tick) schedule(app, TICK_MS);
                    pending.finish();
                }
            });
        } catch (RejectedExecutionException busy) {
            if (tick) schedule(app, TICK_MS);
            pending.finish();
        }
    }

    /** Fetch and store the summary for one widget, then repaint it. Shared by the keys and the periodic tick. */
    static void refresh(Context context, String what) throws Exception {
        if ("chat".equals(what)) {
            JSONObject old = AxxChatStore.read(context);
            AxxChatStore.write(context, AxxChatClient.state(context, old != null && old.optBoolean("hidden", false), false));
            AxxChatWidget.refreshAll(context);
        } else if ("avatar".equals(what)) {
            AxxAvatarWidget.write(context, AxxAvatarClient.read(context));
        } else {
            AxxAgentsWidget.refreshFromPc(context);
        }
    }

    /** Home-screen center widgets: refresh from PC and apply explicit assistance controls. */
    static void refreshCenter(Context context, String what) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        String action = null;
        if ("assistance_pause".equals(what)) action = "pause";
        else if ("assistance_resume".equals(what)) action = "resume";
        else if ("assistance_stop".equals(what)) action = "stop";
        if (action != null) {
            JSONObject body = new JSONObject().put("action", action);
            AxxPcClient.exchange(profile, "/v1/widgets/assistance", "POST", body);
        }
        AxxCenterWidget.refreshFromPc(context);
    }

    private static final int LYRICS_CODE = 71;

    private static PendingIntent lyricsIntent(Context context) {
        return PendingIntent.getBroadcast(context, LYRICS_CODE, new Intent(context, AxxRefreshReceiver.class).setAction(ACTION).putExtra(EXTRA_WHAT, "lyrics_tick"),
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static final android.os.Handler MAIN = new android.os.Handler(android.os.Looper.getMainLooper());
    private static volatile Context chainContext;
    private static final Runnable BEAT = () -> {
        Context app = chainContext;
        if (app == null) return;
        try { WORK.execute(() -> { try { lyricsTick(app, false); } catch (Exception ignored) { /* offline: the held lyric stays */ } }); } catch (RejectedExecutionException busy) { /* a step is already running */ }
    };

    /**
     * Arm the next lyric repaint, or cancel the chain when the lyrics are off or no lyrics widget is placed.
     * Android never delivers an alarm sooner than 5 s after it is set (AlarmManager's min_futurity), and lyric lines change every 2-4 s, so while the phone is awake
     * the precise step is a timer inside this process; the alarm is only the heartbeat that restarts the chain if the process was killed or the CPU slept (so no exact-alarm permission is needed).
     */
    static void scheduleLyrics(Context context, long delayMs) {
        AlarmManager alarms = context.getSystemService(AlarmManager.class);
        if (alarms == null) return;
        PendingIntent chain = lyricsIntent(context);
        MAIN.removeCallbacks(BEAT);
        if (!AxxLyricsWidget.enabled(context) || AxxLyricsWidget.count(context) == 0) { alarms.cancel(chain); return; }
        long wait = Math.max(0L, delayMs);
        if (wait <= 10_000L) { chainContext = context.getApplicationContext(); MAIN.postDelayed(BEAT, wait); }
        // Inexact and non-waking, like every other alarm of the app: awake, the timer above does the work and each step replaces this one before it fires.
        alarms.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + (wait <= 10_000L ? Math.max(wait, 5_000L) : wait), chain);
    }

    private static void cancelLyricsSchedule(Context context) {
        MAIN.removeCallbacks(BEAT);
        chainContext = null;
        AlarmManager alarms = context.getSystemService(AlarmManager.class);
        if (alarms != null) alarms.cancel(lyricsIntent(context));
    }

    /**
     * One step of the lyric chain: refresh from the PC when the held data is old (only while the phone is awake), repaint, and arm
     * the next step just before the next line. With the screen off the chain stops; a tap or the 10-minute tick starts it again.
     */
    static volatile int repaints;
    static volatile long lastLateMs;
    private static volatile int lastLine = -2;
    private static volatile long lastFetchAttempt;
    private static final java.util.concurrent.atomic.AtomicBoolean fetching = new java.util.concurrent.atomic.AtomicBoolean();
    private static final java.util.concurrent.ExecutorService FETCH = java.util.concurrent.Executors.newSingleThreadExecutor();

    static void lyricsTick(Context context, boolean forced) {
        if (!AxxLyricsWidget.enabled(context) || AxxLyricsWidget.count(context) == 0) return;
        android.os.PowerManager power = context.getSystemService(android.os.PowerManager.class);
        boolean awake = power != null && power.isInteractive();
        if (AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(context))) {
            // No LRCLIB or PC request: only render the current cached lyric and local session.
            JSONObject local = AxxLyricsStore.readForDisplay(context);
            AxxLyricsWidget.refreshAll(context);
            org.json.JSONArray lines = local == null ? null : local.optJSONArray("lines");
            int at = lines == null ? -1 : AxxLyricsStore.indexAt(lines, AxxLyricsStore.positionShown(local, System.currentTimeMillis()));
            if (AxxLyricsGeneration.shouldSchedule(awake, local != null && local.optBoolean("playing"),
                local != null && "synced".equals(local.optString("state")), at, lines == null ? 0 : lines.length()))
                scheduleLyrics(context, AxxLyricsStore.msToNextLine(local, System.currentTimeMillis()));
            else cancelLyricsSchedule(context);
            return;
        }
        JSONObject state = AxxLyricsStore.read(context);
        long now = System.currentTimeMillis(), age = state == null ? Long.MAX_VALUE : now - state.optLong("fetched", 0);
        boolean playing = state != null && state.optBoolean("playing");
        if (forced) {
            try { state = AxxLyricsWidget.fetch(context); } catch (Exception offline) { /* keep what is held */ }
        } else if (awake && age > (playing ? 12_000L : 20_000L) && now - lastFetchAttempt > 12_000L && fetching.compareAndSet(false, true)) {
            lastFetchAttempt = now;   // a slow or failing network never holds up the repaints: the position is re-anchored on a second thread
            Context app = context.getApplicationContext();
            FETCH.execute(() -> {
                try { AxxLyricsWidget.fetch(app); AxxLyricsWidget.refreshAll(app); scheduleLyrics(app, AxxLyricsStore.msToNextLine(AxxLyricsStore.read(app), System.currentTimeMillis())); }
                catch (Exception offline) { /* keep what is held */ }
                finally { fetching.set(false); }
            });
        }
        AxxLyricsWidget.refreshAll(context);
        if (state != null && state.optBoolean("playing") && state.optJSONArray("lines") != null) {   // how far past the line start the repaint landed (the target is ~20 ms)
            int at = AxxLyricsStore.indexAt(state.optJSONArray("lines"), AxxLyricsStore.positionShown(state, System.currentTimeMillis()));
            if (at >= 0 && at != lastLine) {
                lastLine = at;
                lastLateMs = Math.round((AxxLyricsStore.positionShown(state, System.currentTimeMillis()) - state.optJSONArray("lines").optJSONArray(at).optDouble(0)) * 1000);
                repaints++;
                android.util.Log.d("AxxLyrics", "repaint line=" + at + " late_ms=" + lastLateMs);
            }
        }
        // Awake: right before the next line. Asleep: a slow, non-waking alarm only fires once the phone is awake again, so the chain resumes by itself when the screen turns on.
        long next = awake || forced ? AxxLyricsStore.msToNextLine(state, System.currentTimeMillis()) : 60_000L;
        scheduleLyrics(context, next);
    }

    static int dynamicWidgets(Context context) {
        return AxxAgentsWidget.count(context) + AxxSingleAgentWidget.countAll(context) + AxxUsageWidget.count(context) + AxxStatusWidget.count(context) + AxxTelegramWidget.count(context) + AxxMediaWidget.count(context) + AxxChatWidget.count(context) + AxxAvatarWidget.count(context) + AxxLyricsWidget.count(context);
    }

    /** One pass of the tick: each widget the user placed is fetched on its own, so one failing route never blocks the others. */
    static void tick(Context context) {
        String[] kinds = {"agents", "chat", "avatar"};
        int[] placed = {AxxAgentsWidget.count(context) + AxxSingleAgentWidget.countAll(context) + AxxUsageWidget.count(context) + AxxStatusWidget.count(context) + AxxTelegramWidget.count(context) + AxxMediaWidget.count(context), AxxChatWidget.count(context), AxxAvatarWidget.count(context)};
        for (int i = 0; i < kinds.length; i++) {
            if (placed[i] == 0) continue;
            try { refresh(context, kinds[i]); }
            catch (Exception offline) { /* keep the stored data; the repaint below ages it honestly */ }
        }
        AxxAgentsWidget.refreshAll(context);
        AxxStatusWidget.refreshAll(context);   // also repaints the Telegram and music widgets
        AxxChatWidget.refreshAll(context);
        AxxAvatarWidget.refreshAll(context);
        if (AxxLyricsWidget.count(context) > 0) scheduleLyrics(context, 800L);   // wakes the lyric chain if the screen was off
    }

    private static PendingIntent tickIntent(Context context) {
        return PendingIntent.getBroadcast(context, TICK_CODE, new Intent(context, AxxRefreshReceiver.class).setAction(ACTION).putExtra(EXTRA_WHAT, "tick"),
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    /** Arm the next tick (or cancel it when no dynamic widget is left). Inexact on purpose: no exact-alarm permission and no battery drain. */
    static void schedule(Context context, long delayMs) {
        AlarmManager alarms = context.getSystemService(AlarmManager.class);
        if (alarms == null) return;
        PendingIntent tick = tickIntent(context);
        if (dynamicWidgets(context) == 0) { alarms.cancel(tick); return; }
        alarms.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + delayMs, tick);
    }

    private static void toast(Context context, String text) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(context, text, Toast.LENGTH_SHORT).show());
    }
}
