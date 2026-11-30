package com.axx.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.widget.Toast;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * One tap on a home-screen remote key. Android widgets cannot receive drags or hold a connection, so each tap
 * takes the PC's input lease, sends a fixed typed packet and releases it again. Everything goes through the same
 * /v1/control routes, TLS pin and PC-side approval as the in-app touchpad; the PC still refuses without its grant
 * and drops control the moment its own mouse or keyboard is used. Only keys from this allowlist exist, and the
 * receiver is not exported, so no other app can send them.
 */
public class AxxRemoteReceiver extends BroadcastReceiver {
    static final String ACTION = "com.axx.mobile.REMOTE_KEY";
    static final String EXTRA_OP = "op";
    private static final String[] KEYS = {"Escape", "Tab", "Backspace", "Enter", "Delete", "Space", "Meta",
        "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"};
    // One tap at a time: a queue of repeated taps would replay input long after the user stopped.
    private static final ThreadPoolExecutor WORK = new ThreadPoolExecutor(1, 1, 0L, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(1));
    private static final int MOVE_STEPS = 6, MOVE_STEP_PIXELS = 10, SCROLL_NOTCH = 120;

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
        } else if (op.startsWith("key:")) {
            String name = op.substring(4);
            boolean allowed = false;
            for (String candidate : KEYS) allowed |= candidate.equals(name);
            if (!allowed) return null;
            events.put(key(name, true)); events.put(key(name, false));
        } else return null;
        return events;
    }

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION.equals(intent.getAction())) return;
        JSONArray events;
        try { events = events(intent.getStringExtra(EXTRA_OP)); } catch (JSONException invalid) { return; }
        if (events == null) return;
        PendingResult pending = goAsync();
        Context app = context.getApplicationContext();
        try {
            WORK.execute(() -> {
                try { send(app, events); android.util.Log.i("AxxRemote", "sent " + events.length() + " events"); }
                catch (Exception failure) { android.util.Log.w("AxxRemote", "not sent: " + failure.getClass().getSimpleName()); toast(app, describe(failure)); }
                finally { pending.finish(); }
            });
        } catch (RejectedExecutionException busy) { pending.finish(); }
    }

    private static String describe(Exception failure) {
        if (failure instanceof javax.net.ssl.SSLException) return "No se pudo verificar la identidad de tu PC. Genera un QR nuevo.";
        if (failure instanceof java.io.IOException) return "No se pudo contactar con tu PC. Revisa Wi-Fi/Tailscale y que Axx esté abierto.";
        String message = failure.getMessage();
        return message == null || message.isEmpty() ? "La PC no aceptó la orden." : message;
    }

    private static void toast(Context context, String text) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(context, text, Toast.LENGTH_SHORT).show());
    }

    private static JSONObject data(JSONObject response) throws JSONException { return response.getJSONObject("data"); }

    private static void send(Context context, JSONArray events) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        String leaseId = null, bootId = null;
        try {
            JSONObject granted = data(AxxPcClient.exchange(profile, "/v1/control/acquire", "POST",
                new JSONObject().put("request_id", UUID.randomUUID().toString()).put("visible", true)));
            JSONObject lease = granted.optJSONObject("lease");
            if (lease == null || !"granted".equals(lease.optString("state"))) throw new IllegalStateException("La PC no concedió el control.");
            leaseId = lease.getString("lease_id");
            bootId = granted.getString("boot_id");
            long started = SystemClock.elapsedRealtime();
            JSONObject confirmed = data(AxxPcClient.exchange(profile, "/v1/control/renew", "POST",
                new JSONObject().put("lease_id", leaseId).put("boot_id", bootId).put("visible", true)));
            JSONObject nativeState = confirmed.optJSONObject("native");
            JSONObject confirmedLease = confirmed.optJSONObject("lease");
            // Same checks as the in-app touchpad: this exact lease is live and nothing is left pressed on the PC.
            if (nativeState == null || !nativeState.optBoolean("active") || confirmedLease == null || !leaseId.equals(confirmedLease.optString("lease_id"))
                    || !"granted".equals(confirmedLease.optString("state")))
                throw new IllegalStateException("La PC cortó el control antes de enviar. Inténtalo de nuevo.");
            JSONArray keys = nativeState.optJSONArray("keys"), buttons = nativeState.optJSONArray("buttons");
            if ((keys != null && keys.length() > 0) || (buttons != null && buttons.length() > 0)) throw new IllegalStateException("La PC mantiene una tecla pulsada; no se envió nada.");
            if (SystemClock.elapsedRealtime() - started > confirmed.optLong("ttl_ms", 3000)) throw new IllegalStateException("La confirmación llegó tarde; no se envió nada.");
            AxxPcClient.exchange(profile, "/v1/control/events", "POST",
                new JSONObject().put("lease_id", leaseId).put("boot_id", bootId).put("seq", 1).put("events", events));
        } finally {
            if (leaseId != null) {
                try { AxxPcClient.exchange(profile, "/v1/control/release", "POST", new JSONObject().put("lease_id", leaseId).put("boot_id", bootId)); }
                catch (Exception ignored) { /* the PC releases the input when the short lease expires */ }
            }
        }
    }
}
