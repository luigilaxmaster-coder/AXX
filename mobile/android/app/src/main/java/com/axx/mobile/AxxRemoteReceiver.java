package com.axx.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.widget.Toast;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * One tap on a home-screen remote key. Android widgets cannot receive drags or hold a connection, so each tap goes
 * through the PC's normal /v1/control routes: take (or keep, for rapid taps) the short input lease, confirm it, send
 * one fixed typed packet, and let go shortly after the last tap. The PC still needs its own approval for this phone,
 * drops control the moment its mouse or keyboard is used, and never replays input after an uncertain outcome.
 * Only operations from the allowlist below exist, and this receiver is not exported, so no other app can send them.
 */
public class AxxRemoteReceiver extends BroadcastReceiver {
    static final String ACTION = "com.axx.mobile.REMOTE_KEY";
    static final String EXTRA_OP = "op";
    private static final String[] KEYS = {"Escape", "Tab", "Backspace", "Enter", "Delete", "Space", "Meta",
        "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown",
        "MediaPlayPause", "MediaNext", "MediaPrevious", "VolumeUp", "VolumeDown", "VolumeMute"};
    // Shortcuts people actually need from a couch. Nothing that closes or kills windows (no Alt+F4, no Ctrl+Alt+Del).
    private static final String[][] COMBOS = {{"ctrl+c", "Control", "C"}, {"ctrl+v", "Control", "V"}, {"ctrl+x", "Control", "X"},
        {"ctrl+z", "Control", "Z"}, {"ctrl+y", "Control", "Y"}, {"ctrl+a", "Control", "A"}, {"ctrl+s", "Control", "S"},
        {"alt+tab", "Alt", "Tab"}, {"win+d", "Meta", "D"}};
    static final int MAX_TYPED = 2000, TEXT_PER_PACKET = 400;
    private static final int MOVE_STEPS = 6, MOVE_STEP_PIXELS = 10, SCROLL_NOTCH = 120;
    // The PC's lease lasts 3 s from each renewal. Reuse it for taps closer than this, and release shortly after the last tap.
    private static final long REUSE_MS = 2000, RELEASE_AFTER_MS = 2200;
    // One tap at a time: queued repeats would replay input long after the user stopped.
    private static final ScheduledThreadPoolExecutor WORK = new ScheduledThreadPoolExecutor(1);
    private static final ArrayBlockingQueue<Boolean> PENDING_TAPS = new ArrayBlockingQueue<>(2);

    private static String leaseId, bootId;
    private static long seq, renewedAt;
    private static ScheduledFuture<?> release;

    private static JSONObject move(int x, int y) throws JSONException { return new JSONObject().put("type", "move").put("x", x).put("y", y); }
    private static JSONObject button(String name, boolean down) throws JSONException { return new JSONObject().put("type", "button").put("button", name).put("down", down); }
    private static JSONObject key(String name, boolean down) throws JSONException { return new JSONObject().put("type", "key").put("key", name).put("down", down); }

    /** The typed packet for an allowlisted operation, or null for anything else. */
    static JSONArray events(String op) throws JSONException {
        if (op == null || op.length() > 24) return null;
        JSONArray events = new JSONArray();
        if (op.startsWith("mv:")) {
            int x = 0, y = 0;
            switch (op.substring(3)) {
                case "L": x = -MOVE_STEP_PIXELS; break;
                case "R": x = MOVE_STEP_PIXELS; break;
                case "U": y = -MOVE_STEP_PIXELS; break;
                case "D": y = MOVE_STEP_PIXELS; break;
                default: return null;
            }
            for (int i = 0; i < MOVE_STEPS; i++) events.put(move(x, y));   // a short glide, not a jump
        } else if (op.startsWith("click:") || op.startsWith("dbl:")) {
            String name = op.substring(op.indexOf(':') + 1);
            if (!"left".equals(name) && !"right".equals(name)) return null;
            for (int i = op.startsWith("dbl:") ? 2 : 1; i > 0; i--) { events.put(button(name, true)); events.put(button(name, false)); }
        } else if (op.startsWith("scroll:")) {
            String direction = op.substring(7);
            if (!"up".equals(direction) && !"down".equals(direction)) return null;
            events.put(new JSONObject().put("type", "scroll").put("x", 0).put("y", "up".equals(direction) ? -SCROLL_NOTCH : SCROLL_NOTCH));
        } else if (op.startsWith("combo:")) {
            String[] combo = null;
            for (String[] candidate : COMBOS) if (candidate[0].equals(op.substring(6))) combo = candidate;
            if (combo == null) return null;
            events.put(key(combo[1], true)); events.put(key(combo[2], true)); events.put(key(combo[2], false)); events.put(key(combo[1], false));
        } else if (op.startsWith("key:")) {
            String name = op.substring(4);
            boolean allowed = false;
            for (String candidate : KEYS) allowed |= candidate.equals(name);
            if (!allowed) return null;
            events.put(key(name, true)); events.put(key(name, false));
        } else return null;
        return events;
    }

    /** Typed text as typed packets: text events (<= 512 characters each on the PC) with Enter between lines. */
    static java.util.List<JSONArray> textPackets(String text) throws JSONException {
        if (text == null) throw new IllegalArgumentException("Escribe algo primero.");
        String normalized = text.replace("\r\n", "\n").replace('\r', '\n');
        if (normalized.length() > MAX_TYPED) throw new IllegalArgumentException("Máximo " + MAX_TYPED + " caracteres por envío.");
        java.util.List<JSONArray> packets = new java.util.ArrayList<>();
        JSONArray current = new JSONArray();
        int chars = 0;
        String[] lines = normalized.split("\n", -1);
        for (int index = 0; index < lines.length; index++) {
            String line = lines[index];
            for (int from = 0; from < line.length(); ) {
                int to = Math.min(line.length(), from + TEXT_PER_PACKET);
                if (to < line.length() && Character.isHighSurrogate(line.charAt(to - 1))) to--;   // never split a surrogate pair
                String piece = line.substring(from, to).replace(String.valueOf((char) 0), "");
                if (!piece.isEmpty()) {
                    if (current.length() > 0 && (chars + piece.length() > TEXT_PER_PACKET || current.length() >= 14)) { packets.add(current); current = new JSONArray(); chars = 0; }
                    current.put(new JSONObject().put("type", "text").put("text", piece));
                    chars += piece.length();
                }
                from = to;
            }
            if (index < lines.length - 1) {
                if (current.length() >= 14) { packets.add(current); current = new JSONArray(); chars = 0; }
                current.put(key("Enter", true)); current.put(key("Enter", false));
            }
        }
        if (current.length() > 0) packets.add(current);
        if (packets.isEmpty()) throw new IllegalArgumentException("Escribe algo primero.");
        return packets;
    }

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION.equals(intent.getAction())) return;
        JSONArray events;
        try { events = events(intent.getStringExtra(EXTRA_OP)); } catch (JSONException invalid) { return; }
        if (events == null) return;
        Context app = context.getApplicationContext();
        if (!PENDING_TAPS.offer(Boolean.TRUE)) { buzz(app, false); return; }   // a third tap while two wait is dropped, never queued
        buzz(app, true);   // the tap was received
        PendingResult pending = goAsync();
        try {
            WORK.execute(() -> {
                PENDING_TAPS.poll();
                try { send(app, events); android.util.Log.i("AxxRemote", "sent " + events.length() + " events"); }
                catch (Exception failure) {
                    android.util.Log.w("AxxRemote", "not sent: " + failure.getClass().getSimpleName() + " " + String.valueOf(failure.getMessage()));
                    buzz(app, false);
                    toast(app, describe(failure));
                }
                finally { pending.finish(); }
            });
        } catch (RejectedExecutionException busy) { PENDING_TAPS.poll(); pending.finish(); }
    }

    private static void buzz(Context context, boolean ok) {
        try {
            Vibrator vibrator = context.getSystemService(Vibrator.class);
            if (vibrator == null || !vibrator.hasVibrator()) return;
            vibrator.vibrate(ok ? VibrationEffect.createOneShot(12, VibrationEffect.DEFAULT_AMPLITUDE)
                : VibrationEffect.createWaveform(new long[]{0, 60, 50, 60}, -1));
        } catch (RuntimeException ignored) { /* haptics are a courtesy; the tap itself already ran */ }
    }

    static String describe(Exception failure) {
        if (failure instanceof javax.net.ssl.SSLException) return "No se pudo verificar la identidad de tu PC. Genera un QR nuevo.";
        if (failure instanceof java.io.IOException) return "No se pudo contactar con tu PC. Revisa Wi-Fi/Tailscale y que Axx esté abierto.";
        String message = failure.getMessage();
        if (message != null && message.contains("terminó"))
            return "La PC canceló el control: detecta ratón o teclado propios en uso (o de otra herramienta). Suelta el ratón del PC e inténtalo de nuevo.";
        return message == null || message.isEmpty() ? "La PC no aceptó la orden." : message;
    }

    private static void toast(Context context, String text) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(context, text, Toast.LENGTH_SHORT).show());
    }

    private static JSONObject data(JSONObject response) throws JSONException { return response.getJSONObject("data"); }

    private static boolean refusedForGood(Exception failure) {
        // Another owner holds the lease, or this phone lacks the PC's approval: trying again cannot help.
        String message = failure instanceof IllegalStateException ? failure.getMessage() : null;
        return message != null && (message.contains("Ya existe") || message.contains("Autoriza"));
    }

    private static boolean controlEnded(Exception failure) {
        // Definite PC refusals made before any input is injected; safe to retry once on a fresh lease.
        String message = failure instanceof IllegalStateException ? failure.getMessage() : null;
        return message != null && (message.contains("terminó") || message.contains("Sesión distinta") || message.contains("caducó"));
    }

    private static synchronized void drop() { leaseId = bootId = null; seq = 0; renewedAt = 0; }

    private static synchronized void cancelRelease() { if (release != null) { release.cancel(false); release = null; } }

    private static synchronized void scheduleRelease(Context context) {
        cancelRelease();
        release = WORK.schedule(() -> releaseIfIdle(context), RELEASE_AFTER_MS, TimeUnit.MILLISECONDS);
    }

    private static synchronized void releaseIfIdle(Context context) {
        if (leaseId == null || SystemClock.elapsedRealtime() - renewedAt < RELEASE_AFTER_MS - 100) return;
        String lease = leaseId, boot = bootId;
        drop();
        try { AxxPcClient.exchange(AxxPcClient.load(context), "/v1/control/release", "POST", new JSONObject().put("lease_id", lease).put("boot_id", boot)); }
        catch (Exception ignored) { /* the PC releases the input when the short lease expires */ }
    }

    private static void acquire(JSONObject profile) throws Exception {
        JSONObject granted = data(AxxPcClient.exchange(profile, "/v1/control/acquire", "POST",
            new JSONObject().put("request_id", UUID.randomUUID().toString()).put("visible", true)));
        JSONObject lease = granted.optJSONObject("lease");
        if (lease == null || !"granted".equals(lease.optString("state"))) throw new IllegalStateException("La PC no concedió el control.");
        synchronized (AxxRemoteReceiver.class) { leaseId = lease.getString("lease_id"); bootId = granted.getString("boot_id"); seq = 0; renewedAt = 0; }
    }

    private static void confirm(JSONObject profile) throws Exception {
        long started = SystemClock.elapsedRealtime();
        JSONObject confirmed = data(AxxPcClient.exchange(profile, "/v1/control/renew", "POST",
            new JSONObject().put("lease_id", leaseId).put("boot_id", bootId).put("visible", true)));
        JSONObject nativeState = confirmed.optJSONObject("native"), confirmedLease = confirmed.optJSONObject("lease");
        // Same checks as the in-app touchpad: this exact lease is live and nothing is left pressed on the PC.
        if (nativeState == null || !nativeState.optBoolean("active") || confirmedLease == null || !leaseId.equals(confirmedLease.optString("lease_id"))
                || !"granted".equals(confirmedLease.optString("state")))
            throw new IllegalStateException("El control terminó antes de enviar. Inténtalo de nuevo.");
        JSONArray keys = nativeState.optJSONArray("keys"), buttons = nativeState.optJSONArray("buttons");
        if ((keys != null && keys.length() > 0) || (buttons != null && buttons.length() > 0)) throw new IllegalStateException("La PC mantiene una tecla pulsada; no se envió nada.");
        if (SystemClock.elapsedRealtime() - started > confirmed.optLong("ttl_ms", 3000)) throw new IllegalStateException("La confirmación llegó tarde; no se envió nada.");
        synchronized (AxxRemoteReceiver.class) { renewedAt = SystemClock.elapsedRealtime(); }
    }

    static synchronized void send(Context context, JSONArray events) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        cancelRelease();
        for (int attempt = 0; ; attempt++) {
            boolean reused = leaseId != null && SystemClock.elapsedRealtime() - renewedAt < REUSE_MS;
            boolean packetSent = false;
            try {
                if (!reused) { drop(); acquire(profile); }
                confirm(profile);
                long next = seq + 1;
                packetSent = true;   // from here an uncertain outcome must never be replayed
                AxxPcClient.exchange(profile, "/v1/control/events", "POST",
                    new JSONObject().put("lease_id", leaseId).put("boot_id", bootId).put("seq", next).put("events", events));
                seq = next;
                renewedAt = SystemClock.elapsedRealtime();
                scheduleRelease(context);
                return;
            } catch (Exception failure) {
                // An uncertain outcome (timeout after sending) is never retried: input is not replayed.
                // Before the packet leaves nothing was injected, so a fresh lease is always safe to retry; after it, only a
                // refusal the PC made before injecting ("el control terminó") is. Local PC input cancels leases within moments.
                boolean retry = attempt < 2 && !refusedForGood(failure) && (!packetSent || controlEnded(failure));
                String stale = leaseId, staleBoot = bootId;
                drop();
                if (stale != null) {   // free the PC's lease now so the next tap does not meet "a session already exists"
                    try { AxxPcClient.exchange(profile, "/v1/control/release", "POST", new JSONObject().put("lease_id", stale).put("boot_id", staleBoot)); }
                    catch (Exception ignored) { /* it expires on its own within 3 s */ }
                }
                if (!retry) throw failure;
                try { Thread.sleep(120); } catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); throw failure; }
            }
        }
    }
}
