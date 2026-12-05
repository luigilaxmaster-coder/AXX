package com.axx.mobile;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Base64;
import com.getcapacitor.JSObject;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.JSONObject;
import org.json.JSONArray;

/** An explicitly started, time-bounded audio session; PCM is never saved to disk. */
public final class AxxAmbientAudioService extends Service {
    static final String START = "com.axx.mobile.AMBIENT_START", STOP = "com.axx.mobile.AMBIENT_STOP";
    private static final String CHANNEL = "axx_ambient_audio";
    private static final AtomicBoolean ACTIVE = new AtomicBoolean();
    private static volatile String state = "idle", error = "", activeDirection = "";
    private final AtomicBoolean running = new AtomicBoolean();
    private final Object audioLock = new Object();
    private volatile AudioRecord recorder;
    private volatile AudioTrack player;
    private volatile boolean workerFinished = true;
    private volatile long lastAck;
    private long transcriptAt;
    private int transcriptCursor = -1;
    private String transcriptText = "";
    private volatile JSONObject activeProfile;
    private volatile String activeSession;
    private PowerManager.WakeLock wakeLock;

    static boolean isActive() { return ACTIVE.get(); }
    static boolean isStreaming() { return ACTIVE.get() && ("starting".equals(state) || "active".equals(state)); }
    static JSObject status() { return new JSObject().put("state", state).put("direction", activeDirection).put("error", error); }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || STOP.equals(intent.getAction())) { stopSelf(); return START_NOT_STICKY; }
        String session = intent.getStringExtra("session_id"), direction = intent.getStringExtra("direction");
        if (!START.equals(intent.getAction()) || session == null || !session.matches("[0-9a-f]{32}")
                || !("phone_to_pc".equals(direction) || "pc_to_phone".equals(direction)) || !ACTIVE.compareAndSet(false, true)) {
            stopSelf(); return START_NOT_STICKY;
        }
        activeDirection = direction; error = ""; state = "starting"; running.set(true);
        activeSession = session;
        transcriptAt = 0; transcriptCursor = -1; transcriptText = ""; AxxAmbientWidget.updateText(this, "");
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Audio entre dispositivos", NotificationManager.IMPORTANCE_LOW));
        Intent stopIntent = new Intent(this, AxxAmbientAudioService.class).setAction(STOP);
        PendingIntent stop = PendingIntent.getService(this, 1, stopIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        String message = "phone_to_pc".equals(direction) ? "Micrófono del teléfono compartido con la PC" : "Escuchando el audio de la PC";
        Notification notification = new Notification.Builder(this, CHANNEL).setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("AXX · Sesión de audio activa").setContentText(message).setOngoing(true)
            .addAction(new Notification.Action.Builder(null, "Detener", stop).build()).build();
        try {
            int type = "phone_to_pc".equals(direction) ? ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE : ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK;
            if (Build.VERSION.SDK_INT >= 29) startForeground(1402, notification, type); else startForeground(1402, notification);
            PowerManager power = getSystemService(PowerManager.class);
            if (power != null) { wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "AXX:ambientAudio"); wakeLock.acquire(600_000L); }
            workerFinished = false;
            lastAck = SystemClock.elapsedRealtime();
            new Thread(() -> runSession(session, direction, startId), "axx-ambient-audio").start();
            new Thread(() -> {
                while (running.get()) {
                    try { Thread.sleep(1000); } catch (InterruptedException interrupted) { return; }
                    if (SystemClock.elapsedRealtime() - lastAck > 12_000L) {
                        error = "Se perdió la conexión; la sesión se detuvo."; state = "error";
                        running.set(false); stopSelf(startId); return;
                    }
                }
            }, "axx-ambient-watchdog").start();
        } catch (RuntimeException failure) {
            workerFinished = true; error = "No se pudo iniciar el servicio de audio."; state = "error"; stopSelf();
        }
        return START_NOT_STICKY;
    }

    private JSONObject exchange(JSONObject profile, String path, JSONObject body) throws Exception {
        JSONObject result = AxxPcClient.exchange(profile, path, "POST", body);
        lastAck = SystemClock.elapsedRealtime();
        return result;
    }

    private void runSession(String session, String direction, int startId) {
        JSONObject profile = null;
        try {
            profile = AxxPcClient.load(getApplicationContext());
            if (profile == null) throw new IllegalStateException("Enlaza primero la PC.");
            if (!running.get()) return;
            activeProfile = profile;
            exchange(profile, "/v1/ambient/activate", new JSONObject().put("session_id", session));
            if (!running.get()) return;
            long heartbeat = SystemClock.elapsedRealtime(), deadline = heartbeat + 600_000L;
            state = "active";
            if ("phone_to_pc".equals(direction)) {
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
                    throw new IllegalStateException("Permiso de micrófono revocado.");
                int minimum = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
                if (minimum <= 0) throw new IllegalStateException("Micrófono no disponible.");
                synchronized (audioLock) {
                    if (!running.get()) return;
                    if (!AxxMicrophoneLease.acquire(this)) throw new IllegalStateException("Otro proceso de AXX usa el micrófono.");
                    recorder = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT, Math.max(minimum, 32000));
                    if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("Micrófono no disponible.");
                    recorder.startRecording();
                }
                byte[] pcm = new byte[16000]; int sequence = 0;
                while (running.get() && SystemClock.elapsedRealtime() < deadline) {
                    int count = recorder.read(pcm, 0, pcm.length);
                    if (!running.get()) break;
                    if (count <= 0 || (count & 1) != 0) throw new IllegalStateException("Se interrumpió el micrófono.");
                    exchange(profile, "/v1/ambient/audio", new JSONObject().put("session_id", session).put("sequence", sequence++)
                        .put("pcm", Base64.encodeToString(pcm, 0, count, Base64.NO_WRAP)));
                    if (SystemClock.elapsedRealtime() - heartbeat >= 4000) { heartbeat(profile, session); heartbeat = SystemClock.elapsedRealtime(); }
                    updateTranscript(profile, session);
                }
            } else {
                int minimum = AudioTrack.getMinBufferSize(16000, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
                if (minimum <= 0) throw new IllegalStateException("Salida de audio no disponible.");
                synchronized (audioLock) {
                    if (!running.get()) return;
                    player = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
                        .setAudioFormat(new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                        .setBufferSizeInBytes(Math.max(minimum, 32000)).setTransferMode(AudioTrack.MODE_STREAM).build();
                    if (player.getState() != AudioTrack.STATE_INITIALIZED) throw new IllegalStateException("Salida de audio no disponible.");
                    player.play();
                }
                while (running.get() && SystemClock.elapsedRealtime() < deadline) {
                    JSONObject response = exchange(profile, "/v1/ambient/read", new JSONObject().put("session_id", session));
                    if (!running.get()) break;
                    JSONObject data = response.optJSONObject("data");
                    if (data == null) Thread.sleep(150);
                    else {
                        byte[] pcm = Base64.decode(data.getString("pcm"), Base64.DEFAULT);
                        if (pcm.length == 0 || pcm.length > 32000 || (pcm.length & 1) != 0) throw new IllegalStateException("Audio inválido.");
                        if (player.write(pcm, 0, pcm.length) < 0) throw new IllegalStateException("Falló la salida de audio.");
                    }
                    if (SystemClock.elapsedRealtime() - heartbeat >= 4000) { heartbeat(profile, session); heartbeat = SystemClock.elapsedRealtime(); }
                    updateTranscript(profile, session);
                }
            }
        } catch (Exception failure) {
            if (running.get()) { state = "error"; error = "La sesión terminó o perdió conexión."; }
        } finally {
            if (profile != null) try { exchange(profile, "/v1/ambient/stop", new JSONObject().put("session_id", session)); } catch (Exception ignored) { }
            workerFinished = true;
            if (!running.get()) ACTIVE.set(false);
            stopSelf(startId);
        }
    }
    private void heartbeat(JSONObject profile, String session) throws Exception {
        exchange(profile, "/v1/ambient/heartbeat", new JSONObject().put("session_id", session));
    }
    private void updateTranscript(JSONObject profile, String session) throws Exception {
        long now = SystemClock.elapsedRealtime();
        if (now - transcriptAt < 2000) return;
        transcriptAt = now;
        JSONObject response = exchange(profile, "/v1/ambient/transcript", new JSONObject().put("session_id", session).put("after", transcriptCursor));
        if (!running.get()) return;
        JSONObject data = response.optJSONObject("data"); JSONArray lines = data == null ? null : data.optJSONArray("lines");
        for (int i = 0; lines != null && i < lines.length(); i++) {
            JSONObject line = lines.optJSONObject(i); if (line == null) continue;
            int sequence = line.optInt("sequence", -1); String text = line.optString("text", "");
            if (sequence <= transcriptCursor || text.isEmpty()) continue;
            transcriptCursor = sequence; transcriptText = (transcriptText + "\n" + text).trim();
            if (transcriptText.length() > 1000) transcriptText = transcriptText.substring(transcriptText.length() - 1000);
            AxxAmbientWidget.updateText(getApplicationContext(), transcriptText);
        }
    }
    @Override public void onDestroy() {
        running.set(false);
        JSONObject profile = activeProfile; String session = activeSession;
        activeProfile = null; activeSession = null;
        if (profile != null && session != null) new Thread(() -> {
            try { AxxPcClient.exchange(profile, "/v1/ambient/stop", "POST", new JSONObject().put("session_id", session)); }
            catch (Exception ignored) { /* the remote lease still expires on lost heartbeat */ }
        }, "axx-ambient-stop").start();
        synchronized (audioLock) {
            AudioRecord input = recorder; recorder = null;
            if (input != null) { try { input.stop(); } catch (Exception ignored) { } input.release(); }
            AxxMicrophoneLease.release(this);
            AudioTrack output = player; player = null;
            if (output != null) { try { output.stop(); } catch (Exception ignored) { } output.release(); }
        }
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        if (!"error".equals(state)) state = "idle";
        activeDirection = ""; if (workerFinished) ACTIVE.set(false);
        transcriptText = ""; AxxAmbientWidget.updateText(this, "");
        super.onDestroy();
    }
}
