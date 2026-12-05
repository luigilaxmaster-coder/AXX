package com.axx.mobile;

import android.content.Context;
import android.util.AtomicFile;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The last few chat messages the home-screen chat widget shows. Rebuilt field by field on every write and read, so only
 * a role and a short text per message can ever be stored; it never holds credentials or anything but this summary.
 */
final class AxxChatStore {
    static final String FILE = "chat-state.json";
    private static final int MAX_MESSAGES = 4, MAX_TEXT = 240;

    private AxxChatStore() {}

    static String clip(String value, int max) {
        if (value == null) return null;
        StringBuilder clean = new StringBuilder();
        boolean space = false;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            boolean blank = Character.isWhitespace(c) || Character.isISOControl(c);
            if (blank) { space = clean.length() > 0; continue; }
            if (space) { clean.append(' '); space = false; }
            clean.append(c);
        }
        String text = clean.toString();
        if (text.isEmpty()) return null;
        return text.length() <= max ? text : text.substring(0, max - 1) + "…";
    }

    static JSONObject sanitize(JSONObject input) throws JSONException {
        if (input == null || input.optInt("version", 0) != 1) throw new IllegalArgumentException("Invalid chat summary");
        JSONObject out = new JSONObject().put("version", 1).put("hidden", input.optBoolean("hidden", false))
            .put("available", input.optBoolean("available", true)).put("pending", input.optBoolean("pending", false));
        String reason = input.isNull("reason") ? null : input.optString("reason", null);
        if ("history_disabled".equals(reason) || "no_conversation".equals(reason)) out.put("reason", reason);
        String conversation = input.isNull("conversation_id") ? null : input.optString("conversation_id", null);
        if (conversation != null && !conversation.isEmpty() && conversation.length() <= 160) out.put("conversation_id", conversation);
        JSONArray source = input.optJSONArray("messages"), kept = new JSONArray();
        int from = source == null ? 0 : Math.max(0, source.length() - MAX_MESSAGES);
        for (int i = from; source != null && i < source.length(); i++) {
            JSONObject message = source.optJSONObject(i);
            if (message == null) continue;
            String role = message.optString("role", ""), text = clip(message.isNull("text") ? null : message.optString("text", null), MAX_TEXT);
            if (text == null || !("user".equals(role) || "assistant".equals(role))) continue;
            JSONObject clean = new JSONObject().put("role", role).put("text", text);
            double at = message.optDouble("at", Double.NaN);
            if (!Double.isNaN(at) && !Double.isInfinite(at) && at > 0) clean.put("at", at);
            kept.put(clean);
        }
        return out.put("messages", kept);
    }

    static JSONObject read(Context context) {
        try {
            JSONObject raw = new JSONObject(new String(new AtomicFile(new File(context.getFilesDir(), FILE)).readFully(), StandardCharsets.UTF_8));
            return sanitize(raw).put("saved_at", raw.optLong("saved_at", 0));
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    static void write(Context context, JSONObject sanitized) throws Exception {
        JSONObject state = sanitize(sanitized).put("saved_at", System.currentTimeMillis());
        AtomicFile file = new AtomicFile(new File(context.getFilesDir(), FILE));
        FileOutputStream output = null;
        try {
            output = file.startWrite();
            output.write(state.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw error;
        }
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), FILE)).delete();
    }
}
