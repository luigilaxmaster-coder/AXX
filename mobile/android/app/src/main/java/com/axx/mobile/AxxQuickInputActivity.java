package com.axx.mobile;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognizerIntent;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * A small window opened from a home-screen widget: type or dictate, then either send the text to Axx's chat ("chat") or type it
 * on the PC ("type"). It runs without the main app. A chat message is sent under one command id and, if the answer to "did it
 * arrive?" is unclear, it is looked up by that id and never sent again on its own.
 */
public class AxxQuickInputActivity extends Activity {
    static final String EXTRA_MODE = "mode", EXTRA_VOICE = "voice";
    private static final int REQUEST_VOICE = 71, POLL_SECONDS = 150;
    private static final String PREFS = "axx_quick_input", PENDING_ID = "pending_id", PENDING_TEXT = "pending_text";

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private boolean chatMode, busy, available = true, destroyed;
    private String conversationId = "";
    private EditText input;
    private TextView reply, status;
    private Button send, mic;

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private TextView label(String text, int sp, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(sp);
        view.setTextColor(color);
        if (bold) view.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        return view;
    }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        chatMode = !"type".equals(getIntent().getStringExtra(EXTRA_MODE));
        setFinishOnTouchOutside(true);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(18), dp(20), dp(16));
        root.addView(label(chatMode ? "Chat con Axx" : "Escribir en el PC", 18, 0xFFEDF0F6, true));
        status = label(chatMode ? "Cargando el chat…" : "Escribe aquí; se teclea en la ventana activa de tu PC.", 12, 0xFFA7B0BF, false);
        status.setPadding(0, dp(2), 0, dp(8));
        root.addView(status);
        if (chatMode) {
            ScrollView scroll = new ScrollView(this);
            reply = label("", 15, 0xFFEDF0F6, false);
            reply.setTextIsSelectable(true);
            reply.setPadding(dp(12), dp(10), dp(12), dp(10));
            scroll.addView(reply);
            scroll.setVisibility(View.GONE);
            scroll.setTag("reply-scroll");
            root.addView(scroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(150)));
        }
        input = new EditText(this);
        input.setHint(chatMode ? "Escribe a Axx…" : "Texto para el PC…");
        input.setHintTextColor(0xFF7B8494);
        input.setTextColor(0xFFEDF0F6);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setMinLines(2);
        input.setMaxLines(6);
        input.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        input.setGravity(Gravity.TOP | Gravity.START);
        root.addView(input, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(10), 0, 0);
        mic = new Button(this);
        mic.setText("Dictar");
        mic.setOnClickListener(view -> dictate());
        send = new Button(this);
        send.setText(chatMode ? "Enviar" : "Teclear");
        send.setOnClickListener(view -> submit());
        row.addView(mic, new LinearLayout.LayoutParams(0, dp(52), 1f));
        row.addView(send, new LinearLayout.LayoutParams(0, dp(52), 1.4f));
        root.addView(row);
        setContentView(root);
        if (chatMode) { showStored(); reconcilePending(); loadState(); }
        if (getIntent().getBooleanExtra(EXTRA_VOICE, false)) dictate();
    }

    @Override protected void onDestroy() { destroyed = true; io.shutdownNow(); super.onDestroy(); }

    private void say(String text) { ui.post(() -> { if (!destroyed) status.setText(text); }); }

    private void busy(boolean value) {
        busy = value;
        ui.post(() -> { if (destroyed) return; send.setEnabled(!value); mic.setEnabled(!value); });
    }

    private void showReply(String text) {
        ui.post(() -> {
            if (destroyed || reply == null) return;
            reply.setText(text);
            ((View) reply.getParent()).setVisibility(text == null || text.isEmpty() ? View.GONE : View.VISIBLE);
        });
    }

    private void showStored() {
        JSONObject state = AxxChatStore.read(this);
        if (state == null) return;
        JSONArray messages = state.optJSONArray("messages");
        StringBuilder text = new StringBuilder();
        for (int i = Math.max(0, messages.length() - 2); i < messages.length(); i++) {
            JSONObject message = messages.optJSONObject(i);
            text.append("user".equals(message.optString("role")) ? "Tú: " : "Axx: ").append(message.optString("text")).append("\n\n");
        }
        if (!state.optBoolean("hidden", false)) showReply(text.toString().trim());
        conversationId = state.optString("conversation_id", "");
        available = state.optBoolean("available", true);
    }

    private void loadState() {
        io.execute(() -> {
            try {
                boolean hidden = AxxChatStore.read(this) != null && AxxChatStore.read(this).optBoolean("hidden", false);
                JSONObject state = AxxChatClient.state(this, hidden, false);
                AxxChatStore.write(this, state);
                AxxChatWidget.refreshAll(this);
                conversationId = state.optString("conversation_id", "");
                available = state.optBoolean("available", true);
                String reason = state.optString("reason", "");
                say(!available ? ("history_disabled".equals(reason) ? "Activa «Guardar historial» en el chat del PC para chatear desde aquí."
                    : "Elige una conversación guardada en Axx del PC.") : "Listo · mismas aprobaciones que el chat del PC.");
                if (!hidden) showReply(latestExchange(state));
            } catch (Exception failure) { say(AxxRemoteReceiver.describe(failure)); }
        });
    }

    private static String latestExchange(JSONObject state) {
        JSONArray messages = state.optJSONArray("messages");
        StringBuilder text = new StringBuilder();
        for (int i = Math.max(0, messages.length() - 2); i < messages.length(); i++) {
            JSONObject message = messages.optJSONObject(i);
            text.append("user".equals(message.optString("role")) ? "Tú: " : "Axx: ").append(message.optString("text")).append("\n\n");
        }
        return text.toString().trim();
    }

    private void dictate() {
        Intent speech = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.getDefault().toLanguageTag())
            .putExtra(RecognizerIntent.EXTRA_PROMPT, chatMode ? "Habla con Axx" : "Dicta el texto");
        try { startActivityForResult(speech, REQUEST_VOICE); }
        catch (ActivityNotFoundException missing) { say("Este teléfono no tiene dictado por voz disponible."); }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != REQUEST_VOICE || result != RESULT_OK || data == null) return;
        ArrayList<String> heard = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
        if (heard == null || heard.isEmpty()) return;
        String current = input.getText().toString();
        input.setText(current.isEmpty() ? heard.get(0) : current + " " + heard.get(0));
        input.setSelection(input.getText().length());
        say("Revisa el texto y pulsa " + (chatMode ? "Enviar." : "Teclear."));   // dictated text is never sent without a tap
    }

    private void submit() {
        String text = input.getText().toString().trim();
        if (busy) return;
        if (text.isEmpty()) { say("Escribe o dicta algo primero."); return; }
        if (chatMode) sendChat(text); else typeOnPc(text);
    }

    private void typeOnPc(String text) {
        busy(true);
        say("Tecleando en el PC…");
        io.execute(() -> {
            try {
                for (JSONArray packet : AxxRemoteReceiver.textPackets(text)) AxxRemoteReceiver.send(this, packet);
                ui.post(() -> { if (!destroyed) input.setText(""); });
                say("Escrito en el PC ✓");
            } catch (Exception failure) { say(AxxRemoteReceiver.describe(failure)); }
            finally { busy(false); }
        });
    }

    private SharedPreferences prefs() { return getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    private void sendChat(String text) {
        if (!available || conversationId.isEmpty()) { say("El chat no está disponible: revisa «Guardar historial» y la conversación en Axx del PC."); return; }
        String commandId = UUID.randomUUID().toString();
        prefs().edit().putString(PENDING_ID, commandId).putString(PENDING_TEXT, text).apply();
        busy(true);
        say("Enviando…");
        io.execute(() -> {
            try {
                AxxChatClient.send(this, conversationId, text, commandId);
                ui.post(() -> { if (!destroyed) input.setText(""); });
                waitForReply(commandId);
            } catch (Exception failure) { reconcile(commandId, failure); }
            finally { busy(false); }
        });
    }

    /** The send itself failed or timed out: ask the PC about this exact id; never send the text again by itself. */
    private void reconcile(String commandId, Exception failure) {
        try {
            JSONObject task = AxxChatClient.command(this, commandId);
            say("Axx recibió tu mensaje.");
            ui.post(() -> { if (!destroyed) input.setText(""); });
            followUp(commandId, task);
        } catch (Exception lookup) {
            String message = lookup.getMessage() == null ? "" : lookup.getMessage();
            if (message.contains("404")) {
                prefs().edit().remove(PENDING_ID).remove(PENDING_TEXT).apply();
                say("No se envió. " + AxxRemoteReceiver.describe(failure) + " Tu texto sigue aquí.");
            } else say("Entrega sin confirmar. Revisa el chat de la PC antes de reenviar.");
        }
    }

    private void reconcilePending() {
        String id = prefs().getString(PENDING_ID, null), text = prefs().getString(PENDING_TEXT, null);
        if (id == null) return;
        io.execute(() -> {
            try {
                JSONObject task = AxxChatClient.command(this, id);
                say("Tu último mensaje llegó a la PC.");
                followUp(id, task);
            } catch (Exception unknown) {
                String message = unknown.getMessage() == null ? "" : unknown.getMessage();
                if (message.contains("404")) {
                    prefs().edit().remove(PENDING_ID).remove(PENDING_TEXT).apply();
                    ui.post(() -> { if (!destroyed && text != null && input.getText().length() == 0) input.setText(text); });
                    say("El último mensaje no llegó a enviarse; lo dejé en el cuadro para que decidas.");
                }
            }
        });
    }

    private void followUp(String commandId, JSONObject task) throws Exception {
        String state = task.optString("state", "");
        if ("queued".equals(state) || "running".equals(state)) { waitForReply(commandId); return; }
        finish(commandId, task);
    }

    private void waitForReply(String commandId) throws Exception {
        say("Axx está respondiendo…");
        markPending(true);
        for (int i = 0; i < POLL_SECONDS && !destroyed; i++) {
            JSONObject task = AxxChatClient.command(this, commandId);
            String state = task.optString("state", "");
            if (!"queued".equals(state) && !"running".equals(state)) { finish(commandId, task); return; }
            Thread.sleep(1000);
        }
        markPending(false);
        say("Axx sigue trabajando en la PC; la respuesta aparecerá en el widget cuando termine.");
    }

    private void markPending(boolean pending) {
        try {
            JSONObject state = AxxChatStore.read(this);
            if (state == null) return;
            AxxChatStore.write(this, state.put("pending", pending));
            AxxChatWidget.refreshAll(this);
        } catch (Exception ignored) { /* the widget refresh is a courtesy */ }
    }

    private void finish(String commandId, JSONObject task) {
        prefs().edit().remove(PENDING_ID).remove(PENDING_TEXT).apply();
        String state = task.optString("state", "");
        try {
            boolean hidden = AxxChatStore.read(this) != null && AxxChatStore.read(this).optBoolean("hidden", false);
            JSONObject fresh = AxxChatClient.state(this, hidden, false);
            AxxChatStore.write(this, fresh);
            AxxChatWidget.refreshAll(this);
            if ("completed".equals(state)) {
                say("Listo.");
                if (!hidden) showReply(latestExchange(fresh));
                return;
            }
        } catch (Exception ignored) { markPending(false); }
        JSONObject error = task.optJSONObject("result") == null ? null : task.optJSONObject("result").optJSONObject("error");
        String message = error == null ? null : error.optString("message", null);
        say("outcome_unknown".equals(state) ? "Entrega sin confirmar. Revisa el chat de la PC antes de reenviar." : message != null ? message : "No se pudo completar.");
    }
}
